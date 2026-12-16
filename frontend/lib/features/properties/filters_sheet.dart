import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/security/validators.dart';
import '../../core/widgets/buttons.dart';
import '../../core/widgets/common.dart';
import '../../core/widgets/inputs.dart';
import '../../core/widgets/selectors.dart';
import '../../domain/models.dart';
import 'property_providers.dart';

/// Filters shown depend on the selected category/type. Edits are kept in a
/// local copy and only applied on "Show results".
class FiltersSheet extends ConsumerStatefulWidget {
  const FiltersSheet({super.key});
  @override
  ConsumerState<FiltersSheet> createState() => _FiltersSheetState();
}

class _FiltersSheetState extends ConsumerState<FiltersSheet> {
  final _form = GlobalKey<FormState>();
  late SearchFilters f = ref.read(searchFiltersProvider);
  late final _area = TextEditingController(text: f.area);
  late final _society = TextEditingController(text: f.society);
  late final _sizeMin = TextEditingController(text: f.sizeMin?.toString() ?? '');
  late final _sizeMax = TextEditingController(text: f.sizeMax?.toString() ?? '');
  late final _rentMin = TextEditingController(text: f.rentMin?.toString() ?? '');
  late final _rentMax = TextEditingController(text: f.rentMax?.toString() ?? '');

  @override
  void dispose() {
    for (final c in [_area, _society, _sizeMin, _sizeMax, _rentMin, _rentMax]) {
      c.dispose();
    }
    super.dispose();
  }

  String? _optMoney(String? v) => (v ?? '').isEmpty ? null : Validators.money(v, min: 0, label: 'Rent');
  String? _optSize(String? v) => (v ?? '').isEmpty ? null : Validators.positiveNumber(v, label: 'size');

  void _apply() {
    if (!_form.currentState!.validate()) return;
    final rMin = int.tryParse(_rentMin.text), rMax = int.tryParse(_rentMax.text);
    final sMin = double.tryParse(_sizeMin.text), sMax = double.tryParse(_sizeMax.text);
    if (rMin != null && rMax != null && rMin > rMax) return showToast(context, 'Minimum rent is higher than maximum');
    if (sMin != null && sMax != null && sMin > sMax) return showToast(context, 'Minimum size is larger than maximum');
    ref.read(searchFiltersProvider.notifier).set(f.copyWith(
          area: Validators.clean(_area.text),
          society: Validators.clean(_society.text),
          rentMin: () => rMin,
          rentMax: () => rMax,
          sizeMin: () => sMin,
          sizeMax: () => sMax,
        ),);
    Navigator.of(context).pop();
  }

  void _reset() {
    setState(() => f = f.reset());
    for (final c in [_area, _society, _sizeMin, _sizeMax, _rentMin, _rentMax]) {
      c.clear();
    }
    showToast(context, 'Filters reset');
  }

  @override
  Widget build(BuildContext context) {
    final type = f.type;
    final residential = f.category == Category.residential;
    final house = residential && (type == null || type == PropertyType.house);
    return Form(
      key: _form,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const SheetHeader('Filters'),
          Text('Showing filters for: ${type?.label ?? (residential ? 'All residential' : 'All commercial')}', style: Theme.of(context).textTheme.bodySmall),
          FieldRow([
            AppTextField(label: 'City', initialValue: f.city, enabled: false),
            AppTextField(label: 'Area', controller: _area, maxLength: 60, hint: 'Any'),
            AppTextField(label: 'Society', controller: _society, maxLength: 60, hint: 'Any'),
          ]),
          FieldRow([
            AppTextField(label: 'Size min', controller: _sizeMin, keyboardType: const TextInputType.numberWithOptions(decimal: true), maxLength: 8, validator: _optSize),
            AppTextField(label: 'Size max', controller: _sizeMax, keyboardType: const TextInputType.numberWithOptions(decimal: true), maxLength: 8, validator: _optSize),
            AppDropdown<SizeUnit>(label: 'Unit', value: f.unit, items: SizeUnit.values, itemLabel: (u) => u.label, onChanged: (u) => setState(() => f = f.copyWith(unit: u))),
          ]),
          FieldRow([
            AppTextField(label: 'Rent min (PKR)', controller: _rentMin, digitsOnly: true, maxLength: 8, keyboardType: TextInputType.number, validator: _optMoney),
            AppTextField(label: 'Rent max (PKR)', controller: _rentMax, digitsOnly: true, maxLength: 8, keyboardType: TextInputType.number, validator: _optMoney),
          ]),
          if (house)
            FieldRow([
              AppDropdown<int?>(label: 'Portions', value: f.portions, items: const [null, 1, 2, 3], itemLabel: (v) => v?.toString() ?? 'Any', onChanged: (v) => setState(() => f = f.copyWith(portions: () => v))),
              AppDropdown<int?>(label: 'Storeys', value: f.storeys, items: const [null, 1, 2, 3], itemLabel: (v) => v?.toString() ?? 'Any', onChanged: (v) => setState(() => f = f.copyWith(storeys: () => v))),
            ]),
          if (type == PropertyType.hostelRoom)
            AppDropdown<String?>(label: 'Room type', value: f.roomType, items: const [null, 'Single room', 'Shared room'], itemLabel: (v) => v ?? 'Any', onChanged: (v) => setState(() => f = f.copyWith(roomType: () => v))),
          if (!residential)
            AppDropdown<String?>(label: 'Floor / market level', value: f.floorLevel, items: const [null, 'Ground floor', 'First floor', 'Basement'], itemLabel: (v) => v ?? 'Any', onChanged: (v) => setState(() => f = f.copyWith(floorLevel: () => v))),
          if (residential && type != PropertyType.hostelRoom) ...[
            const FieldLabel('Bedrooms'),
            ChoiceChips<int?>(options: const [null, 1, 2, 3, 4], selected: f.bedrooms, labelOf: (v) => v == null ? 'Any' : (v == 4 ? '4+' : '$v'), onSelected: (v) => setState(() => f = f.copyWith(bedrooms: () => v))),
            FieldRow([
              AppDropdown<int?>(label: 'Bathrooms', value: f.bathrooms, items: const [null, 1, 2, 3], itemLabel: (v) => v == null ? 'Any' : (v == 3 ? '3+' : '$v'), onChanged: (v) => setState(() => f = f.copyWith(bathrooms: () => v))),
              AppDropdown<Furnishing?>(label: 'Furnished', value: f.furnishing, items: const [null, ...Furnishing.values], itemLabel: (v) => v == null ? 'Any' : _furn(v), onChanged: (v) => setState(() => f = f.copyWith(furnishing: () => v))),
            ]),
          ],
          const Gap(8),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Parking required', style: TextStyle(fontWeight: FontWeight.w700)),
            value: f.parking,
            onChanged: (v) => setState(() => f = f.copyWith(parking: v)),
          ),
          const Gap(8),
          Row(children: [
            Expanded(child: AppButton.secondary('Reset', onPressed: _reset)),
            const SizedBox(width: 10),
            Expanded(child: AppButton('Show results', onPressed: _apply)),
          ],),
        ],
      ),
    );
  }
}

String _furn(Furnishing f) => switch (f) {
      Furnishing.unfurnished => 'Unfurnished',
      Furnishing.semi => 'Semi-furnished',
      Furnishing.furnished => 'Furnished',
    };

String furnishingLabel(Furnishing f) => _furn(f);

class SortSheet extends ConsumerWidget {
  const SortSheet({super.key});
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final s = ref.watch(searchFiltersProvider).sort;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SheetHeader('Sort by'),
        const Gap(8),
        RadioList<SortOrder>(
          options: SortOrder.values,
          selected: s,
          labelOf: (o) => o.label,
          onSelected: (o) {
            ref.read(searchFiltersProvider.notifier).sort(o);
            Navigator.of(context).pop();
          },
        ),
      ],
    );
  }
}
