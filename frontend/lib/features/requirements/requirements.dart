import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../app/theme.dart';
import '../../core/security/validators.dart';
import '../../core/utils/format.dart';
import '../../core/widgets/buttons.dart';
import '../../core/widgets/common.dart';
import '../../core/widgets/inputs.dart';
import '../../data/repositories.dart';
import '../../domain/models.dart';
import '../properties/property_providers.dart';

class Requirements extends AsyncNotifier<List<Requirement>> {
  @override
  Future<List<Requirement>> build() => ref.read(requirementRepositoryProvider).list();

  /// Optimistic on/off switch with rollback.
  Future<void> setActive(Requirement r, bool active) async {
    final before = state.valueOrNull ?? const <Requirement>[];
    state = AsyncData([for (final x in before) x.id == r.id ? x.copyWith(active: active) : x]);
    try {
      await ref.read(requirementRepositoryProvider).setActive(r.id, active);
    } catch (_) {
      state = AsyncData(before);
      rethrow;
    }
  }

  Future<void> save(Requirement r, {String? id}) async {
    await ref.read(requirementRepositoryProvider).save(r, id: id);
    state = AsyncData(await ref.read(requirementRepositoryProvider).list());
  }

  Future<void> remove(String id) async {
    await ref.read(requirementRepositoryProvider).delete(id);
    state = AsyncData([...?state.valueOrNull?.where((r) => r.id != id)]);
  }
}

final requirementsProvider = AsyncNotifierProvider<Requirements, List<Requirement>>(Requirements.new);

class RequirementsScreen extends ConsumerWidget {
  const RequirementsScreen({super.key});
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final list = ref.watch(requirementsProvider);
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            ScreenHeader(title: 'My requirements', onBack: () => context.pop()),
            Expanded(
              child: AsyncBody<List<Requirement>>(
                value: list,
                onRetry: () => ref.invalidate(requirementsProvider),
                data: (items) => ListView(
                  padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                  children: [
                    Text('Get notified when a newly approved property matches an active requirement.', style: Theme.of(context).textTheme.bodySmall),
                    const Gap(12),
                    if (items.isEmpty) const EmptyView(message: 'No requirements yet.', icon: Icons.manage_search_rounded),
                    for (final r in items) ...[_RequirementCard(r: r), const Gap(14)],
                  ],
                ),
              ),
            ),
            BottomBar(child: AppButton('+ New requirement', onPressed: () => context.push('/requirements/new'))),
          ],
        ),
      ),
    );
  }
}

class _RequirementCard extends ConsumerWidget {
  const _RequirementCard({required this.r});
  final Requirement r;
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final t = Theme.of(context).textTheme;
    final size = r.sizeMin == null && r.sizeMax == null ? null : '${r.sizeMin ?? 0}–${r.sizeMax ?? '∞'} ${r.unit.label.toLowerCase()}';
    final detail = [
      if (size != null) size,
      if (r.portions != null) '${r.portions} portions',
      if (r.bedrooms != null) '${r.bedrooms} bed',
      '${pkr(r.budgetMin)}–${number(r.budgetMax)}',
    ].join(' · ');
    final matches = r.exactMatches + r.partialMatches == 0 ? 'No matches yet' : '${r.exactMatches} exact · ${r.partialMatches} partial match →';
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(children: [
            Expanded(child: Text(r.title, style: t.titleSmall)),
            Switch(
              value: r.active,
              onChanged: (v) async {
                try {
                  await ref.read(requirementsProvider.notifier).setActive(r, v);
                  if (context.mounted) showToast(context, v ? 'Requirement activated' : 'Requirement paused');
                } catch (e) {
                  if (context.mounted) showError(context, e);
                }
              },
            ),
          ],),
          Text(detail, style: t.bodySmall),
          if (r.locations.length > 1) Text('Areas: ${r.locations.join(', ')}', style: t.bodySmall),
          const Gap(10),
          Row(children: [
            Expanded(
              child: TextButton(
                style: TextButton.styleFrom(padding: EdgeInsets.zero, alignment: Alignment.centerLeft),
                onPressed: r.exactMatches + r.partialMatches == 0
                    ? null
                    : () {
                        ref.read(searchFiltersProvider.notifier).set(SearchFilters(
                              category: r.type.category,
                              type: r.type,
                              area: r.locations.isEmpty ? '' : r.locations.first,
                              rentMin: r.budgetMin,
                              rentMax: r.budgetMax,
                              bedrooms: r.bedrooms,
                            ),);
                        context.go('/home');
                      },
                child: Text(matches, style: const TextStyle(color: AppColors.ink, fontWeight: FontWeight.w700)),
              ),
            ),
            StatusTag(r.active ? 'Active' : 'Paused', color: r.active ? AppColors.yellow : AppColors.grey),
            PopupMenuButton<String>(
              tooltip: 'More',
              onSelected: (v) async {
                if (v == 'edit') {
                  context.push('/requirements/${r.id}/edit', extra: r);
                } else {
                  try {
                    await ref.read(requirementsProvider.notifier).remove(r.id);
                    if (context.mounted) showToast(context, 'Requirement deleted');
                  } catch (e) {
                    if (context.mounted) showError(context, e);
                  }
                }
              },
              itemBuilder: (_) => const [PopupMenuItem(value: 'edit', child: Text('Edit')), PopupMenuItem(value: 'delete', child: Text('Delete'))],
            ),
          ],),
        ],
      ),
    );
  }
}

class RequirementFormScreen extends ConsumerStatefulWidget {
  const RequirementFormScreen({super.key, this.existing});
  final Requirement? existing;
  @override
  ConsumerState<RequirementFormScreen> createState() => _RequirementFormScreenState();
}

class _RequirementFormScreenState extends ConsumerState<RequirementFormScreen> {
  final _form = GlobalKey<FormState>();
  late final Requirement? e = widget.existing;
  late Category _category = e?.type.category ?? Category.residential;
  late PropertyType _type = e?.type ?? PropertyType.house;
  late final _locations = TextEditingController(text: e?.locations.join(', ') ?? '');
  late final _sizeMin = TextEditingController(text: e?.sizeMin?.toString() ?? '');
  late final _sizeMax = TextEditingController(text: e?.sizeMax?.toString() ?? '');
  late SizeUnit _unit = e?.unit ?? SizeUnit.marla;
  late int? _portions = e?.portions;
  late int? _beds = e?.bedrooms;
  late int? _baths = e?.bathrooms;
  late final _min = TextEditingController(text: e == null ? '' : '${e!.budgetMin}');
  late final _max = TextEditingController(text: e == null ? '' : '${e!.budgetMax}');
  late final _prefs = TextEditingController(text: e?.preferences ?? '');
  bool _busy = false;
  bool _saved = false;

  @override
  void dispose() {
    for (final c in [_locations, _sizeMin, _sizeMax, _min, _max, _prefs]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _save() async {
    if (!_form.currentState!.validate()) return;
    final min = int.parse(_min.text), max = int.parse(_max.text);
    if (min > max) return showToast(context, 'Minimum budget is higher than maximum');
    final locations = _locations.text.split(',').map(Validators.clean).where((s) => s.isNotEmpty).take(5).toList();
    setState(() => _busy = true);
    try {
      await ref.read(requirementsProvider.notifier).save(
            Requirement(
              id: e?.id ?? '',
              type: _type,
              locations: locations,
              sizeMin: double.tryParse(_sizeMin.text),
              sizeMax: double.tryParse(_sizeMax.text),
              unit: _unit,
              portions: _type == PropertyType.house ? _portions : null,
              bedrooms: _category == Category.residential ? _beds : null,
              bathrooms: _category == Category.residential ? _baths : null,
              budgetMin: min,
              budgetMax: max,
              preferences: Validators.clean(_prefs.text),
              active: e?.active ?? true,
            ),
            id: e?.id,
          );
      if (mounted) setState(() => _saved = true);
    } catch (err) {
      if (mounted) showError(context, err);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    String? opt(String? v) => (v ?? '').isEmpty ? null : Validators.positiveNumber(v, label: 'size');
    return Scaffold(
      body: SafeArea(
        child: _saved
            ? Center(child: Padding(padding: const EdgeInsets.all(16), child: SuccessView(title: 'Requirement saved', message: 'We will notify you when a matching property is approved.', buttonLabel: 'View my requirements', onDone: () => context.pop())))
            : Column(
                children: [
                  ScreenHeader(title: e == null ? 'New requirement' : 'Edit requirement', onBack: () => context.pop()),
                  Expanded(
                    child: Form(
                      key: _form,
                      child: ListView(
                        padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                        children: [
                          FieldRow([
                            AppDropdown<Category>(label: 'Category', value: _category, items: Category.values, itemLabel: (c) => c == Category.residential ? 'Residential' : 'Commercial', onChanged: (c) => setState(() {
                                  _category = c;
                                  _type = PropertyType.of(c).first;
                                }),),
                            AppDropdown<PropertyType>(label: 'Type', value: _type, items: PropertyType.of(_category), itemLabel: (t) => t.label, onChanged: (t) => setState(() => _type = t)),
                          ]),
                          AppTextField(label: 'Locations (comma separated, up to 5)', controller: _locations, maxLength: 200, validator: (v) => Validators.required(v, label: 'Location', max: 200)),
                          FieldRow([
                            AppTextField(label: 'Size from', controller: _sizeMin, maxLength: 8, keyboardType: const TextInputType.numberWithOptions(decimal: true), validator: opt),
                            AppTextField(label: 'Size to', controller: _sizeMax, maxLength: 8, keyboardType: const TextInputType.numberWithOptions(decimal: true), validator: opt),
                            AppDropdown<SizeUnit>(label: 'Unit', value: _unit, items: SizeUnit.values, itemLabel: (u) => u.label, onChanged: (u) => setState(() => _unit = u)),
                          ]),
                          if (_category == Category.residential)
                            FieldRow([
                              if (_type == PropertyType.house) AppDropdown<int?>(label: 'Portions', value: _portions, items: const [null, 1, 2, 3], itemLabel: (v) => v?.toString() ?? 'Any', onChanged: (v) => setState(() => _portions = v)),
                              AppDropdown<int?>(label: 'Bedrooms', value: _beds, items: const [null, 1, 2, 3, 4], itemLabel: (v) => v == null ? 'Any' : (v == 4 ? '4+' : '$v'), onChanged: (v) => setState(() => _beds = v)),
                              AppDropdown<int?>(label: 'Bathrooms', value: _baths, items: const [null, 1, 2, 3], itemLabel: (v) => v == null ? 'Any' : (v == 3 ? '3+' : '$v'), onChanged: (v) => setState(() => _baths = v)),
                            ]),
                          FieldRow([
                            AppTextField(label: 'Budget min (PKR)', controller: _min, digitsOnly: true, maxLength: 8, keyboardType: TextInputType.number, validator: (v) => Validators.money(v, label: 'Budget')),
                            AppTextField(label: 'Budget max (PKR)', controller: _max, digitsOnly: true, maxLength: 8, keyboardType: TextInputType.number, validator: (v) => Validators.money(v, label: 'Budget')),
                          ]),
                          AppTextField(label: 'Other preferences', controller: _prefs, maxLength: 200, hint: 'e.g. parking, unfurnished', validator: (v) => Validators.optionalText(v, max: 200)),
                        ],
                      ),
                    ),
                  ),
                  BottomBar(child: AppButton('Save requirement', loading: _busy, onPressed: _save)),
                ],
              ),
      ),
    );
  }
}
