import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../app/theme.dart';
import '../../core/utils/format.dart';
import '../../core/widgets/buttons.dart';
import '../../core/widgets/common.dart';
import '../../core/widgets/media.dart';
import '../../data/repositories.dart';
import '../../domain/models.dart';
import '../auth/auth_controller.dart';
import '../visits/visits.dart';
import 'filters_sheet.dart';
import 'property_providers.dart';

class PropertyDetailsScreen extends ConsumerWidget {
  const PropertyDetailsScreen({super.key, required this.id});
  final String id;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final value = ref.watch(propertyProvider(id));
    return Scaffold(
      body: AsyncBody<Property>(
        value: value,
        onRetry: () => ref.invalidate(propertyProvider(id)),
        data: (p) => _Details(p: p),
      ),
    );
  }
}

class _Details extends ConsumerStatefulWidget {
  const _Details({required this.p});
  final Property p;
  @override
  ConsumerState<_Details> createState() => _DetailsState();
}

class _DetailsState extends ConsumerState<_Details> {
  int _photo = 0;
  String? _phone;
  bool _revealing = false;
  bool _opening = false;
  bool _favBusy = false;

  Property get p => widget.p;

  Future<void> _reveal() async {
    setState(() => _revealing = true);
    try {
      final phone = await ref.read(propertyRepositoryProvider).revealPhone(p.id);
      if (mounted) setState(() => _phone = phone);
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _revealing = false);
    }
  }

  Future<void> _call() async {
    if (_phone == null) await _reveal();
    final phone = _phone;
    if (phone == null) return;
    final digits = phone.replaceAll(RegExp(r'[^\d+]'), '');
    final ok = await launchUrl(Uri(scheme: 'tel', path: digits));
    if (!ok && mounted) showToast(context, 'Could not open the phone app');
  }

  Future<void> _chat() async {
    setState(() => _opening = true);
    try {
      final threadId = await ref.read(chatRepositoryProvider).openThread(p.id);
      if (mounted) await context.push('/chat/$threadId');
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _opening = false);
    }
  }

  Future<void> _toggleFav() async {
    if (_favBusy) return;
    setState(() => _favBusy = true);
    try {
      await ref.read(favouritesProvider.notifier).toggle(p);
      if (mounted) showToast(context, p.isFavourite ? 'Removed from favourites' : 'Saved to favourites');
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _favBusy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    final isMine = ref.watch(currentUserProvider)?.id == p.ownerId;
    final visit = isMine ? null : ref.watch(myVisitProvider(p.id)).valueOrNull;
    final photos = p.photos.isEmpty ? [''] : p.photos;
    final specs = <(String, String)>[
      ('Size', p.sizeLabel),
      if (p.type == PropertyType.house) ('Rented as', p.rentMode == RentMode.whole ? 'Whole house' : (p.portionLabel ?? 'Portion')),
      if (p.portions != null) ('Portions', '${p.portions}'),
      if (p.storeys != null) ('Storeys', '${p.storeys}'),
      if (p.bedrooms != null) ('Bedrooms', '${p.bedrooms}'),
      if (p.bathrooms != null) ('Bathrooms', '${p.bathrooms}'),
      if (p.floorNumber != null) ('Floor', '${p.floorNumber}'),
      if (p.roomType != null) ('Room', p.roomType!),
      if (p.floorLevel != null) ('Level', p.floorLevel!),
      ('Furnished', furnishingLabel(p.furnishing)),
      ('Parking', p.parking ? 'Yes' : 'No'),
    ];
    final (String? tag, Color tagColor) = switch (p.match.kind) {
      MatchKind.exact => ('Exact match', AppColors.tagGreen),
      MatchKind.partial => ('Partial match', AppColors.tagYellow),
      MatchKind.none => p.isBoosted ? ('Boosted', AppColors.yellow) : (null, AppColors.grey),
    };

    return Column(
      children: [
        Expanded(
          child: CustomScrollView(
            slivers: [
              SliverToBoxAdapter(
                child: Stack(
                  children: [
                    AnimatedSwitcher(
                      duration: const Duration(milliseconds: 200),
                      child: AppImage(photos[_photo], key: ValueKey(_photo), height: 260 + MediaQuery.paddingOf(context).top, width: double.infinity),
                    ),
                    Positioned(
                      left: 14,
                      top: MediaQuery.paddingOf(context).top + 10,
                      child: RoundIconButton(icon: Icons.arrow_back_ios_new_rounded, tooltip: 'Back', background: Colors.white, onPressed: () => context.canPop() ? context.pop() : context.go('/home')),
                    ),
                    if (!isMine)
                      Positioned(
                        right: 14,
                        top: MediaQuery.paddingOf(context).top + 10,
                        child: RoundIconButton(
                          icon: p.isFavourite ? Icons.favorite_rounded : Icons.favorite_border_rounded,
                          tooltip: p.isFavourite ? 'Remove from favourites' : 'Save to favourites',
                          background: Colors.white,
                          onPressed: _toggleFav,
                        ),
                      ),
                    Positioned(left: 14, bottom: 12, child: StatusTag('${_photo + 1} / ${photos.length} photos${p.videoUrl != null ? ' · video' : ''}', color: Colors.white)),
                  ],
                ),
              ),
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(16, 14, 16, 16),
                sliver: SliverList.list(
                  children: [
                    Row(children: [
                      Expanded(child: Text.rich(TextSpan(children: [TextSpan(text: pkr(p.rent), style: t.headlineSmall), TextSpan(text: '/month', style: t.bodySmall)]))),
                      if (tag != null) StatusTag(tag, color: tagColor),
                    ],),
                    const Gap(4),
                    Text(p.title, style: t.titleMedium),
                    Row(children: [const Icon(Icons.place_outlined, size: 13, color: AppColors.muted), const SizedBox(width: 3), Expanded(child: Text(p.location, style: t.bodySmall))]),
                    if (p.match.kind == MatchKind.partial && p.match.reason.isNotEmpty) ...[
                      const Gap(8),
                      Container(padding: const EdgeInsets.all(10), decoration: BoxDecoration(color: AppColors.cream, borderRadius: BorderRadius.circular(10)), child: Text(p.match.reason, style: const TextStyle(fontWeight: FontWeight.w600))),
                    ],
                    if (photos.length > 1) ...[
                      const Gap(12),
                      SizedBox(
                        height: 58,
                        child: ListView.separated(
                          scrollDirection: Axis.horizontal,
                          itemCount: photos.length,
                          separatorBuilder: (_, __) => const SizedBox(width: 6),
                          itemBuilder: (c, i) => Semantics(
                            button: true,
                            selected: i == _photo,
                            label: 'Photo ${i + 1}',
                            child: GestureDetector(
                              onTap: () => setState(() => _photo = i),
                              child: AnimatedContainer(
                                duration: const Duration(milliseconds: 150),
                                width: 82,
                                decoration: BoxDecoration(borderRadius: BorderRadius.circular(10), border: Border.all(color: i == _photo ? AppColors.yellow : Colors.transparent, width: 3)),
                                child: AppImage(photos[i], radius: 7),
                              ),
                            ),
                          ),
                        ),
                      ),
                    ],
                    const Gap(12),
                    GridView.count(
                      crossAxisCount: 3,
                      shrinkWrap: true,
                      physics: const NeverScrollableScrollPhysics(),
                      mainAxisSpacing: 6,
                      crossAxisSpacing: 6,
                      childAspectRatio: 2.1,
                      children: [
                        for (final s in specs)
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
                            decoration: BoxDecoration(color: const Color(0xFFFAFAF7), borderRadius: BorderRadius.circular(10), border: Border.all(color: AppColors.ink, width: 2)),
                            child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisAlignment: MainAxisAlignment.center, children: [
                              Text(s.$1, style: const TextStyle(fontSize: 11, color: AppColors.muted)),
                              Text(s.$2, style: const TextStyle(fontWeight: FontWeight.w700), maxLines: 1, overflow: TextOverflow.ellipsis),
                            ],),
                          ),
                      ],
                    ),
                    if (p.videoUrl != null) ...[const Gap(14), Text('Video tour', style: t.titleMedium), const Gap(6), AppVideo(p.videoUrl!)],
                    if (p.description.isNotEmpty) ...[const Gap(14), Text('Description', style: t.titleMedium), const Gap(4), Text(p.description)],
                    const Gap(14),
                    AppCard(
                      child: Row(children: [
                        CircleAvatar(radius: 20, backgroundColor: AppColors.yellow, child: Text(p.ownerName.isEmpty ? '?' : p.ownerName[0], style: const TextStyle(fontWeight: FontWeight.w700, color: AppColors.ink))),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                            Text(p.ownerName, style: t.titleSmall),
                            Text(isMine ? 'This is your listing' : (_phone ?? (p.showPhone ? 'Landlord · number hidden' : 'Landlord · chat only')), style: t.bodySmall),
                          ],),
                        ),
                        if (!isMine && p.showPhone && _phone == null) AppButton.secondary('Show number', small: true, expand: false, loading: _revealing, onPressed: _reveal),
                        if (!isMine && _phone != null) AppButton('Call', icon: Icons.call_outlined, small: true, expand: false, onPressed: _call),
                      ],),
                    ),
                    if (visit != null) ...[const Gap(12), VisitStatusBanner(visit: visit)],
                    if (!isMine)
                      TextButton(
                        style: TextButton.styleFrom(padding: EdgeInsets.zero, alignment: Alignment.centerLeft),
                        onPressed: () => context.push('/report?propertyId=${p.id}'),
                        child: const Text('Report this listing', style: TextStyle(color: AppColors.redText, fontWeight: FontWeight.w700)),
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
        BottomBar(
          child: isMine
              ? AppButton('Manage in My properties', onPressed: () => context.go('/my-properties'))
              : Row(children: [
                  if (p.showPhone) ...[
                    SizedBox(width: 56, child: AppButton.secondary('', icon: Icons.call_outlined, loading: _revealing, onPressed: _call)),
                    const SizedBox(width: 10),
                  ],
                  SizedBox(width: 56, child: AppButton.secondary('', icon: Icons.chat_bubble_outline, loading: _opening, onPressed: _chat)),
                  const SizedBox(width: 10),
                  Expanded(
                    child: AppButton(
                      visit?.status == VisitStatus.requested ? 'Visit requested' : 'Request visit',
                      onPressed: visit?.status == VisitStatus.requested || p.status != ListingStatus.approved
                          ? null
                          : () => showAppSheet<void>(context, RequestVisitSheet(propertyId: p.id)),
                    ),
                  ),
                ],),
        ),
      ],
    );
  }
}
