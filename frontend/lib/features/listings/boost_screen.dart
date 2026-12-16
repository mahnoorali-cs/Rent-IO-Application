import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../app/theme.dart';
import '../../core/security/secure_screen.dart';
import '../../core/utils/format.dart';
import '../../core/widgets/buttons.dart';
import '../../core/widgets/common.dart';
import '../../core/widgets/media.dart';
import '../../core/widgets/selectors.dart';
import '../../data/repositories.dart';
import '../../domain/models.dart';
import '../properties/property_providers.dart';
import 'listing_providers.dart';

class BoostScreen extends ConsumerStatefulWidget {
  const BoostScreen({super.key, required this.propertyId});
  final String propertyId;
  @override
  ConsumerState<BoostScreen> createState() => _BoostScreenState();
}

class _BoostScreenState extends ConsumerState<BoostScreen> {
  String? _packageId;
  PaymentChannel _channel = PaymentChannel.jazzcash;
  final _key = newIdempotencyKey();
  bool _busy = false;
  bool _done = false;

  Future<void> _pay(BoostPackage pkg) async {
    setState(() => _busy = true);
    try {
      await ref.read(checkoutProvider).pay(purpose: PaymentPurpose.boost, refId: widget.propertyId, packageId: pkg.id, channel: _channel, idempotencyKey: _key);
      ref.invalidate(myListingsProvider);
      ref.invalidate(propertyProvider(widget.propertyId));
      if (mounted) setState(() => _done = true);
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final property = ref.watch(propertyProvider(widget.propertyId));
    final packages = ref.watch(boostPackagesProvider);
    final t = Theme.of(context).textTheme;
    return SecureScreen(
      child: Scaffold(
        body: SafeArea(
          child: _done
              ? Center(child: Padding(padding: const EdgeInsets.all(16), child: SuccessView(title: 'Boost is live', message: 'Your listing now appears at the top of search results.', buttonLabel: 'Back to My properties', onDone: () => context.go('/my-properties'))))
              : Column(
                  children: [
                    ScreenHeader(title: 'Boost listing', onBack: () => context.pop()),
                    Expanded(
                      child: AsyncBody<List<BoostPackage>>(
                        value: packages,
                        onRetry: () => ref.invalidate(boostPackagesProvider),
                        data: (list) {
                          final selected = list.where((p) => p.id == _packageId).firstOrNull ?? (list.isEmpty ? null : list.last);
                          return ListView(
                            padding: const EdgeInsets.fromLTRB(16, 4, 16, 16),
                            children: [
                              if (property.valueOrNull case final p?)
                                Container(
                                  padding: const EdgeInsets.all(10),
                                  decoration: BoxDecoration(color: AppColors.grey, borderRadius: BorderRadius.circular(12)),
                                  child: Row(children: [
                                    SizedBox(width: 64, height: 52, child: AppImage(p.photos.isEmpty ? '' : p.photos.first, radius: 8)),
                                    const SizedBox(width: 10),
                                    Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Text(p.title, style: t.titleSmall), Text('Boosted listings get top priority in search results.', style: t.bodySmall)])),
                                  ],),
                                ),
                              const Gap(14),
                              Text('Choose a package', style: t.titleMedium),
                              const Gap(8),
                              for (final pkg in list) ...[
                                _PackageCard(pkg: pkg, selected: pkg.id == selected?.id, onTap: () => setState(() => _packageId = pkg.id)),
                                const Gap(10),
                              ],
                              const Gap(4),
                              Text('Pay with', style: t.titleMedium),
                              const Gap(8),
                              RadioList<PaymentChannel>(options: PaymentChannel.values, selected: _channel, labelOf: (c) => c.label, onSelected: (c) => setState(() => _channel = c)),
                              const Gap(8),
                              AppButton(selected == null ? 'Choose a package' : 'Pay ${pkr(selected.price)}', loading: _busy, onPressed: selected == null ? null : () => _pay(selected)),
                            ],
                          );
                        },
                      ),
                    ),
                  ],
                ),
        ),
      ),
    );
  }
}

class _PackageCard extends StatelessWidget {
  const _PackageCard({required this.pkg, required this.selected, required this.onTap});
  final BoostPackage pkg;
  final bool selected;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    return Semantics(
      selected: selected,
      button: true,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 150),
        decoration: BoxDecoration(
          color: selected ? AppColors.cream : Colors.white,
          borderRadius: AppRadius.card,
          border: Border.all(color: AppColors.ink, width: 2),
          boxShadow: selected ? AppShadows.card : null,
        ),
        child: InkWell(
          borderRadius: AppRadius.card,
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [Expanded(child: Text('${pkg.days} days', style: t.titleSmall)), Text(pkr(pkg.price), style: t.titleMedium)]),
              const Gap(3),
              Text(pkg.description, style: t.bodySmall),
            ],),
          ),
        ),
      ),
    );
  }
}
