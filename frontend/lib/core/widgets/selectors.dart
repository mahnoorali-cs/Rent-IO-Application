import 'package:flutter/material.dart';

import '../../app/theme.dart';

/// Single-select pill chips (property types, bedrooms, time of day…).
class ChoiceChips<T> extends StatelessWidget {
  const ChoiceChips({super.key, required this.options, required this.selected, required this.onSelected, this.labelOf});
  final List<T> options;
  final T? selected;
  final ValueChanged<T> onSelected;
  final String Function(T)? labelOf;

  @override
  Widget build(BuildContext context) {
    return Wrap(
      spacing: 6,
      runSpacing: 6,
      children: [
        for (final o in options)
          _Pill(
            label: labelOf?.call(o) ?? '$o',
            selected: o == selected,
            onTap: () => onSelected(o),
          ),
      ],
    );
  }
}

class _Pill extends StatelessWidget {
  const _Pill({required this.label, required this.selected, required this.onTap});
  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      selected: selected,
      button: true,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 150),
        decoration: BoxDecoration(
          color: selected ? AppColors.yellow : AppColors.grey,
          borderRadius: BorderRadius.circular(999),
          boxShadow: selected ? AppShadows.soft : null,
        ),
        child: Material(
          type: MaterialType.transparency,
          child: InkWell(
            borderRadius: BorderRadius.circular(999),
            onTap: onTap,
            child: Container(
              constraints: const BoxConstraints(minHeight: 36),
              padding: const EdgeInsets.symmetric(horizontal: 14),
              alignment: Alignment.center,
              child: Text(label, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 12)),
            ),
          ),
        ),
      ),
    );
  }
}

/// Two- or three-way segmented switch (Residential / Commercial, Phone / Email…).
class Segmented<T> extends StatelessWidget {
  const Segmented({super.key, required this.options, required this.selected, required this.onSelected, required this.labelOf});
  final List<T> options;
  final T selected;
  final ValueChanged<T> onSelected;
  final String Function(T) labelOf;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(3),
      decoration: BoxDecoration(color: AppColors.grey, borderRadius: BorderRadius.circular(12)),
      child: Row(
        children: [
          for (final o in options)
            Expanded(
              child: Semantics(
                selected: o == selected,
                button: true,
                child: AnimatedContainer(
                  duration: const Duration(milliseconds: 150),
                  decoration: BoxDecoration(
                    color: o == selected ? AppColors.yellow : Colors.transparent,
                    borderRadius: BorderRadius.circular(9),
                    boxShadow: o == selected ? AppShadows.soft : null,
                  ),
                  child: InkWell(
                    borderRadius: BorderRadius.circular(9),
                    onTap: () => onSelected(o),
                    child: SizedBox(
                      height: 36,
                      child: Center(child: Text(labelOf(o), style: const TextStyle(fontWeight: FontWeight.w700))),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// Vertical list of radio rows (payment method, tenant, sort order).
class RadioList<T> extends StatelessWidget {
  const RadioList({super.key, required this.options, required this.selected, required this.onSelected, required this.labelOf});
  final List<T> options;
  final T? selected;
  final ValueChanged<T> onSelected;
  final String Function(T) labelOf;

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        for (final o in options)
          Padding(
            padding: const EdgeInsets.only(bottom: 6),
            child: Semantics(
              inMutuallyExclusiveGroup: true,
              checked: o == selected,
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 150),
                decoration: BoxDecoration(
                  color: o == selected ? AppColors.cream : AppColors.grey,
                  borderRadius: BorderRadius.circular(10),
                  boxShadow: o == selected ? AppShadows.soft : null,
                ),
                child: InkWell(
                  borderRadius: BorderRadius.circular(10),
                  onTap: () => onSelected(o),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 11),
                    child: Row(
                      children: [
                        Expanded(child: Text(labelOf(o), style: const TextStyle(fontWeight: FontWeight.w700))),
                        Container(
                          width: 18,
                          height: 18,
                          decoration: BoxDecoration(
                            shape: BoxShape.circle,
                            color: o == selected ? AppColors.yellow : Colors.white,
                            border: Border.all(color: AppColors.ink, width: 2),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
      ],
    );
  }
}
