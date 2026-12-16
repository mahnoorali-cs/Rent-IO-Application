import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/repositories.dart';
import '../../domain/models.dart';

class SearchFiltersController extends Notifier<SearchFilters> {
  @override
  SearchFilters build() => const SearchFilters();
  void set(SearchFilters f) => state = f;
  void category(Category c) => state = state.copyWith(category: c, type: () => null).reset();
  void type(PropertyType? t) => state = state.copyWith(type: () => t);
  void query(String q) => state = state.copyWith(query: q);
  void sort(SortOrder s) => state = state.copyWith(sort: s);
}

final searchFiltersProvider = NotifierProvider<SearchFiltersController, SearchFilters>(SearchFiltersController.new);

/// Paged search results. Rebuilds whenever the filters change; [loadMore]
/// appends the next page; [patch] updates one item (e.g. favourite toggled).
class SearchResults extends AsyncNotifier<List<Property>> {
  int _page = 1;
  bool hasMore = false;
  bool _loadingMore = false;

  @override
  Future<List<Property>> build() async {
    final f = ref.watch(searchFiltersProvider);
    _page = 1;
    final r = await ref.read(propertyRepositoryProvider).search(f, 1);
    hasMore = r.hasMore;
    return r.items;
  }

  Future<void> loadMore() async {
    final current = state.valueOrNull;
    if (!hasMore || _loadingMore || current == null) return;
    _loadingMore = true;
    try {
      final r = await ref.read(propertyRepositoryProvider).search(ref.read(searchFiltersProvider), _page + 1);
      _page++;
      hasMore = r.hasMore;
      state = AsyncData([...current, ...r.items]);
    } catch (_) {
      // Keep what is shown; the next scroll retries.
    } finally {
      _loadingMore = false;
    }
  }

  void patch(Property p) {
    final list = state.valueOrNull;
    if (list == null) return;
    state = AsyncData([for (final x in list) x.id == p.id ? p : x]);
  }
}

final searchResultsProvider = AsyncNotifierProvider<SearchResults, List<Property>>(SearchResults.new);

final propertyProvider = FutureProvider.autoDispose.family<Property, String>((ref, id) => ref.watch(propertyRepositoryProvider).get(id));

class FavouritesController extends AsyncNotifier<List<Property>> {
  @override
  Future<List<Property>> build() => ref.read(propertyRepositoryProvider).favourites();

  /// Optimistic toggle with rollback if the server rejects it.
  Future<void> toggle(Property p) async {
    final next = p.copyWith(isFavourite: !p.isFavourite);
    final before = state.valueOrNull ?? const <Property>[];
    state = AsyncData(next.isFavourite ? [...before.where((x) => x.id != p.id), next] : before.where((x) => x.id != p.id).toList());
    ref.read(searchResultsProvider.notifier).patch(next);
    try {
      await ref.read(propertyRepositoryProvider).setFavourite(p.id, next.isFavourite);
      ref.invalidate(propertyProvider(p.id));
    } catch (e) {
      state = AsyncData(before);
      ref.read(searchResultsProvider.notifier).patch(p);
      rethrow;
    }
  }
}

final favouritesProvider = AsyncNotifierProvider<FavouritesController, List<Property>>(FavouritesController.new);
