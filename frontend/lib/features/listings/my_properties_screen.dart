import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../app/theme.dart';
import '../../core/utils/format.dart';
import '../../core/widgets/buttons.dart';
import '../../core/widgets/common.dart';
import '../../core/widgets/media.dart';
import '../../core/widgets/selectors.dart';
import '../../domain/models.dart';
import '../rent/rent.dart';
import 'listing_providers.dart';
import 'mark_rented_sheet.dart';

enum _Tab { listed, rented }

class MyPropertiesScreen extends ConsumerStatefulWidget {
  const MyPropertiesScreen({super.key});
  @override
  ConsumerState<MyPropertiesScreen> createState() => _MyPropertiesScreenState();
}

class _MyPropertiesScreenState extends ConsumerState<MyPropertiesScreen> {
  _Tab _tab = _Tab.listed;

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 10),
            child: Column(children: [
              Row(children: [
                Expanded(child: Text('My properties', style: Theme.of(context).textTheme.headlineSmall)),
                AppButton('+ Post property', small: true, expand: false, onPressed: () => context.push('/post')),
              ],),
              const Gap(10),
              Segmented<_Tab>(options: _Tab.values, selected: _tab, labelOf: (t) => t == _Tab.listed ? 'Listed by me' : 'Rented by me', onSelected: (t) => setState(() => _tab = t)),
            ],),
          ),
          Expanded(child: _tab == _Tab.listed ? const _Listed() : const _RentedByMe()),
        ],
      ),
    );
  }
}

class _Listed extends ConsumerWidget {
  const _Listed();
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final listings = ref.watch(myListingsProvider);
    return RefreshIndicator(
      color: AppColors.ink,
      onRefresh: () => ref.read(myListingsProvider.notifier).reload(),
      child: AsyncBody<List<Property>>(
        value: listings,
        onRetry: () => ref.invalidate(myListingsProvider),
        data: (list) => ListView(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
          children: [
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(color: AppColors.cream, borderRadius: BorderRadius.circular(12)),
              child: const Text('Your first listing is free. Each additional listing has a small fee.', style: TextStyle(fontWeight: FontWeight.w600)),
            ),
            const Gap(14),
            if (list.isEmpty) EmptyView(message: 'You have not listed a property yet.', icon: Icons.add_home_outlined, action: AppButton('Post your first property', expand: false, onPressed: () => context.push('/post'))),
            for (final p in list) ...[_ListingCard(p: p), const Gap(14)],
          ],
        ),
      ),
    );
  }
}

class _ListingCard extends ConsumerStatefulWidget {
  const _ListingCard({required this.p});
  final Property p;
  @override
  ConsumerState<_ListingCard> createState() => _ListingCardState();
}

class _ListingCardState extends ConsumerState<_ListingCard> {
  bool _busy = false;

  Future<void> _availability(bool available) async {
    setState(() => _busy = true);
    try {
      await ref.read(myListingsProvider.notifier).setAvailable(widget.p.id, available);
      if (mounted) showToast(context, available ? 'Listing is visible again' : 'Listing hidden from search');
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = widget.p;
    final t = Theme.of(context).textTheme;
    final color = switch (p.status) {
      ListingStatus.approved => AppColors.tagGreen,
      ListingStatus.pending => AppColors.tagYellow,
      ListingStatus.rejected => AppColors.tagRed,
      _ => AppColors.grey,
    };
    final line = switch (p.status) {
      ListingStatus.pending => '${pkr(p.rent)}/mo · Waiting for approval',
      ListingStatus.rejected => 'Reason: ${p.rejectReason ?? 'Not approved'}',
      ListingStatus.approved => '${pkr(p.rent)}/mo · ${p.isBoosted ? 'Boosted until ${dayMonth(p.boostedUntil!)}' : 'Not boosted'}',
      _ => '${pkr(p.rent)}/mo',
    };
    Widget small(String label, VoidCallback? onTap, {bool primary = false}) =>
        primary ? AppButton(label, small: true, loading: _busy, onPressed: onTap) : AppButton.secondary(label, small: true, loading: _busy, onPressed: onTap);
    final rentals = ref.watch(rentalsProvider).valueOrNull ?? const <Rental>[];
    String? rentalId;
    for (final r in rentals) {
      if (r.role == RentRole.landlord && r.propertyId == p.id) rentalId = r.id;
    }

    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          InkWell(
            onTap: () => context.push('/property/${p.id}'),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Container(
                width: 72,
                height: 72,
                decoration: BoxDecoration(borderRadius: BorderRadius.circular(10), border: Border.all(color: AppColors.ink, width: 2)),
                child: AppImage(p.photos.isEmpty ? '' : p.photos.first, radius: 8),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Expanded(child: Text(p.title, style: t.titleSmall)), StatusTag(p.status.label, color: color)]),
                  const Gap(4),
                  Text(line, style: t.bodySmall),
                ],),
              ),
            ],),
          ),
          const Gap(10),
          if (p.status == ListingStatus.approved)
            GridView.count(
              crossAxisCount: 2,
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              mainAxisSpacing: 8,
              crossAxisSpacing: 8,
              childAspectRatio: 4.2,
              children: [
                small(p.isBoosted ? 'Extend boost' : 'Boost', () => context.push('/listing/${p.id}/boost'), primary: true),
                small('Visits', () => context.push('/listing/${p.id}/visits')),
                small('Mark as rented', () async {
                  final done = await showAppSheet<bool>(context, MarkRentedSheet(property: p));
                  if (done == true) {
                    ref.invalidate(myListingsProvider);
                    ref.invalidate(rentalsProvider);
                  }
                }),
                small('Edit', () => context.push('/post?edit=${p.id}')),
              ],
            ),
          if (p.status == ListingStatus.approved) ...[const Gap(8), small('Hide from search', () => _availability(false))],
          if (p.status == ListingStatus.unavailable) small('Show in search again', () => _availability(true), primary: true),
          if (p.status == ListingStatus.rejected || p.status == ListingStatus.pending) small(p.status == ListingStatus.rejected ? 'Edit and resubmit' : 'Edit', () => context.push('/post?edit=${p.id}')),
          if (p.status == ListingStatus.rented && rentalId != null) small('Rent record', () => context.push('/rent/$rentalId')),
        ],
      ),
    );
  }
}

class _RentedByMe extends ConsumerWidget {
  const _RentedByMe();
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final rentals = ref.watch(rentalsProvider);
    final t = Theme.of(context).textTheme;
    return RefreshIndicator(
      color: AppColors.ink,
      onRefresh: () => ref.refresh(rentalsProvider.future),
      child: AsyncBody<List<Rental>>(
        value: rentals,
        onRetry: () => ref.invalidate(rentalsProvider),
        data: (all) {
          final mine = all.where((r) => r.role == RentRole.tenant).toList();
          return ListView(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
            children: [
              if (mine.isEmpty) const EmptyView(message: 'Properties you rent through Rent IO appear here.', icon: Icons.key_outlined),
              for (final r in mine) ...[
                AppCard(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Container(width: 72, height: 72, decoration: BoxDecoration(borderRadius: BorderRadius.circular(10), border: Border.all(color: AppColors.ink, width: 2)), child: AppImage(r.propertyPhoto, radius: 8)),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                          Row(children: [Expanded(child: Text(r.propertyTitle, style: t.titleSmall)), const StatusTag('Renting', color: AppColors.yellow)]),
                          const Gap(4),
                          Text('${pkr(r.monthlyRent)}/mo · Landlord: ${r.otherPartyName} · since ${monthYear(r.since)}', style: t.bodySmall),
                        ],),
                      ),
                    ],),
                    const Gap(10),
                    AppButton('Rent record', small: true, onPressed: () => context.push('/rent/${r.id}')),
                  ],),
                ),
                const Gap(14),
              ],
            ],
          );
        },
      ),
    );
  }
}
