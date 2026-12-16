import 'package:flutter/material.dart';

import '../../app/theme.dart';
import '../../domain/models.dart';
import '../utils/format.dart';
import 'common.dart';
import 'media.dart';

class PropertyCard extends StatelessWidget {
  const PropertyCard({super.key, required this.p, required this.onTap});
  final Property p;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    final (String? tag, Color tagColor) = switch (p.match.kind) {
      MatchKind.exact => ('Exact match', AppColors.tagGreen),
      MatchKind.partial => ('Partial match', AppColors.tagYellow),
      MatchKind.none => p.isBoosted ? ('Boosted', AppColors.yellow) : (null, AppColors.grey),
    };
    final meta = [
      p.sizeLabel,
      if (p.bedrooms != null) '${p.bedrooms} bed',
      if (p.bathrooms != null) '${p.bathrooms} bath',
      if (p.portions != null) '${p.portions} portions',
      if (p.floorLevel != null) p.floorLevel!,
      if (p.roomType != null) p.roomType!,
    ].join(' · ');
    return Semantics(
      button: true,
      label: '${p.title}, ${pkr(p.rent)} per month',
      child: AppCard(
        padding: EdgeInsets.zero,
        onTap: onTap,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Stack(
              children: [
                AppImage(p.photos.isEmpty ? '' : p.photos.first, height: 150, width: double.infinity),
                if (tag != null) Positioned(left: 10, top: 10, child: StatusTag(tag, color: tagColor)),
                Positioned(right: 10, bottom: 10, child: StatusTag('${p.photos.length} photos${p.videoUrl != null ? ' · video' : ''}', color: Colors.white)),
              ],
            ),
            const Divider(color: AppColors.ink, thickness: 2, height: 2),
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 10, 12, 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text.rich(TextSpan(children: [
                    TextSpan(text: pkr(p.rent), style: t.titleMedium?.copyWith(fontSize: 16)),
                    TextSpan(text: '/mo', style: t.bodySmall),
                  ],),),
                  const Gap(3),
                  Text(p.title, style: t.titleSmall, maxLines: 1, overflow: TextOverflow.ellipsis),
                  const Gap(2),
                  Text(meta, style: t.bodySmall, maxLines: 1, overflow: TextOverflow.ellipsis),
                  const Gap(2),
                  Row(children: [
                    const Icon(Icons.place_outlined, size: 13, color: AppColors.muted),
                    const SizedBox(width: 3),
                    Expanded(child: Text(p.location, style: t.bodySmall, maxLines: 1, overflow: TextOverflow.ellipsis)),
                  ],),
                ],
              ),
            ),
            if (p.match.kind == MatchKind.partial && p.match.reason.isNotEmpty)
              Container(
                width: double.infinity,
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
                decoration: const BoxDecoration(color: AppColors.cream, border: Border(top: BorderSide(color: AppColors.ink, width: 2))),
                child: Text(p.match.reason, style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600)),
              ),
          ],
        ),
      ),
    );
  }
}
