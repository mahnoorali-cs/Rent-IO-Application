import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../app/theme.dart';
import '../../core/security/validators.dart';
import '../../core/widgets/buttons.dart';
import '../../core/widgets/common.dart';
import '../../core/widgets/property_card.dart';
import '../../core/widgets/selectors.dart';
import '../../domain/models.dart';
import '../notifications/notifications.dart';
import 'filters_sheet.dart';
import 'property_providers.dart';

class HomeScreen extends ConsumerStatefulWidget {
  const HomeScreen({super.key});
  @override
  ConsumerState<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends ConsumerState<HomeScreen> {
  final _search = TextEditingController();
  final _scroll = ScrollController();
  Timer? _debounce;

  @override
  void initState() {
    super.initState();
    _search.text = ref.read(searchFiltersProvider).query;
    _scroll.addListener(() {
      if (_scroll.position.pixels > _scroll.position.maxScrollExtent - 400) {
        ref.read(searchResultsProvider.notifier).loadMore();
      }
    });
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _search.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _onQuery(String v) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 400), () => ref.read(searchFiltersProvider.notifier).query(Validators.clean(v)));
  }

  @override
  Widget build(BuildContext context) {
    final f = ref.watch(searchFiltersProvider);
    final results = ref.watch(searchResultsProvider);
    final unread = ref.watch(unreadCountProvider);
    final t = Theme.of(context).textTheme;
    return SafeArea(
      child: Column(
        children: [
          Container(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 10),
            decoration: const BoxDecoration(border: Border(bottom: BorderSide(color: AppColors.ink, width: 2))),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(children: [const Icon(Icons.place_outlined, size: 13), const SizedBox(width: 3), Text(f.city, style: t.bodySmall)]),
                          Text('Find a rental', style: t.headlineSmall),
                        ],
                      ),
                    ),
                    RoundIconButton(icon: Icons.notifications_none_rounded, tooltip: 'Notifications', badge: unread > 0, onPressed: () => context.push('/notifications')),
                  ],
                ),
                const Gap(10),
                TextField(
                  controller: _search,
                  onChanged: _onQuery,
                  inputFormatters: [Validators.maxLen(80)],
                  textInputAction: TextInputAction.search,
                  decoration: const InputDecoration(hintText: 'Search city, area or society', prefixIcon: Icon(Icons.search, size: 20)),
                ),
                const Gap(10),
                Segmented<Category>(
                  options: Category.values,
                  selected: f.category,
                  labelOf: (c) => c == Category.residential ? 'Residential' : 'Commercial',
                  onSelected: (c) => ref.read(searchFiltersProvider.notifier).category(c),
                ),
                const Gap(10),
                ChoiceChips<PropertyType?>(
                  options: [null, ...PropertyType.of(f.category)],
                  selected: f.type,
                  labelOf: (t) => t?.label ?? 'All',
                  onSelected: (t) => ref.read(searchFiltersProvider.notifier).type(t),
                ),
                const Gap(10),
                Row(
                  children: [
                    Expanded(child: AppButton.secondary('Sort', icon: Icons.swap_vert_rounded, small: true, onPressed: () => showAppSheet<void>(context, const SortSheet()))),
                    const SizedBox(width: 6),
                    Expanded(child: AppButton.secondary(f.activeCount == 0 ? 'Filters' : 'Filters (${f.activeCount})', icon: Icons.tune_rounded, small: true, onPressed: () => showAppSheet<void>(context, const FiltersSheet()))),
                    const SizedBox(width: 6),
                    Expanded(child: AppButton('Requirements', small: true, onPressed: () => context.push('/requirements'))),
                  ],
                ),
              ],
            ),
          ),
          Expanded(
            child: RefreshIndicator(
              color: AppColors.ink,
              onRefresh: () => ref.refresh(searchResultsProvider.future),
              child: AsyncBody<List<Property>>(
                value: results,
                onRetry: () => ref.invalidate(searchResultsProvider),
                data: (items) => items.isEmpty
                    ? ListView(children: const [SizedBox(height: 60), EmptyView(message: 'No properties match these filters yet.\nSave a requirement to get notified.', icon: Icons.search_off_rounded)])
                    : ListView.separated(
                        controller: _scroll,
                        padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
                        itemCount: items.length + 1,
                        separatorBuilder: (_, __) => const Gap(14),
                        itemBuilder: (c, i) {
                          if (i == 0) return SectionTitle('Suggested for you', trailing: Text(f.sort.label, style: t.bodySmall));
                          final p = items[i - 1];
                          return PropertyCard(p: p, onTap: () => context.push('/property/${p.id}'));
                        },
                      ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
