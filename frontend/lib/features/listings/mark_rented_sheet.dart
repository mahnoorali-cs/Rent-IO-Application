import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/security/validators.dart';
import '../../core/utils/format.dart';
import '../../core/widgets/buttons.dart';
import '../../core/widgets/common.dart';
import '../../core/widgets/inputs.dart';
import '../../core/widgets/selectors.dart';
import '../../data/repositories.dart';
import '../../domain/models.dart';
import 'listing_providers.dart';

/// Landlord picks the tenant (someone who chatted or visited) and the rent
/// terms. This starts the monthly rent record for both people.
class MarkRentedSheet extends ConsumerStatefulWidget {
  const MarkRentedSheet({super.key, required this.property});
  final Property property;
  @override
  ConsumerState<MarkRentedSheet> createState() => _MarkRentedSheetState();
}

class _MarkRentedSheetState extends ConsumerState<MarkRentedSheet> {
  final _form = GlobalKey<FormState>();
  late final _rent = TextEditingController(text: '${widget.property.rent}');
  int _dueDay = 5;
  late DateTime _start = DateTime(DateTime.now().year, DateTime.now().month + 1);
  String? _tenantId;
  bool _busy = false;
  bool _done = false;

  @override
  void dispose() {
    _rent.dispose();
    super.dispose();
  }

  Future<void> _confirm() async {
    if (!_form.currentState!.validate()) return;
    if (_tenantId == null) return showToast(context, 'Choose the tenant');
    setState(() => _busy = true);
    try {
      await ref.read(propertyRepositoryProvider).markRented(
            propertyId: widget.property.id,
            tenantId: _tenantId!,
            rent: int.parse(_rent.text),
            dueDay: _dueDay,
            start: _start,
          );
      if (mounted) setState(() => _done = true);
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_done) {
      return SuccessView(title: 'Marked as rented', message: 'The tenant has been notified and the rent record has started.', buttonLabel: 'Done', onDone: () => Navigator.of(context).pop(true));
    }
    final candidates = ref.watch(tenantCandidatesProvider(widget.property.id));
    final now = DateTime.now();
    final months = [for (var i = 0; i < 4; i++) DateTime(now.year, now.month + i)];
    return Form(
      key: _form,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const SheetHeader('Mark as rented'),
          Text('Pick the tenant. A monthly rent record starts for both of you.', style: Theme.of(context).textTheme.bodySmall),
          const FieldLabel('Tenant'),
          AsyncBody<List<TenantCandidate>>(
            value: candidates,
            onRetry: () => ref.invalidate(tenantCandidatesProvider(widget.property.id)),
            data: (list) => list.isEmpty
                ? const Text('Only people who chatted with you or visited can be chosen.')
                : RadioList<String>(options: [for (final c in list) c.id], selected: _tenantId, labelOf: (id) => list.firstWhere((c) => c.id == id).name, onSelected: (id) => setState(() => _tenantId = id)),
          ),
          FieldRow([
            AppTextField(label: 'Monthly rent', controller: _rent, digitsOnly: true, maxLength: 8, keyboardType: TextInputType.number, validator: (v) => Validators.money(v, label: 'Rent')),
            AppDropdown<int>(label: 'Due day', value: _dueDay, items: [for (var i = 1; i <= 28; i++) i], itemLabel: (d) => '$d', onChanged: (d) => setState(() => _dueDay = d)),
            AppDropdown<DateTime>(label: 'Start month', value: months.firstWhere((m) => m == _start, orElse: () => months[1]), items: months, itemLabel: monthYear, onChanged: (m) => setState(() => _start = m)),
          ]),
          const Gap(16),
          AppButton('Confirm', loading: _busy, onPressed: _confirm),
        ],
      ),
    );
  }
}
