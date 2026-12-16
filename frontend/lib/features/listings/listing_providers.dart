import 'dart:math';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../core/config/env.dart';
import '../../core/network/api_exception.dart';
import '../../data/repositories.dart';
import '../../domain/models.dart';

class MyListings extends AsyncNotifier<List<Property>> {
  @override
  Future<List<Property>> build() => ref.read(propertyRepositoryProvider).myListings();

  Future<void> reload() async => state = AsyncData(await ref.read(propertyRepositoryProvider).myListings());

  Future<void> setAvailable(String id, bool available) async {
    await ref.read(propertyRepositoryProvider).setAvailable(id, available);
    await reload();
  }
}

final myListingsProvider = AsyncNotifierProvider<MyListings, List<Property>>(MyListings.new);

final listingQuoteProvider = FutureProvider.autoDispose<ListingQuote>((ref) => ref.watch(propertyRepositoryProvider).quote());
final boostPackagesProvider = FutureProvider.autoDispose<List<BoostPackage>>((ref) => ref.watch(propertyRepositoryProvider).boostPackages());
final tenantCandidatesProvider = FutureProvider.autoDispose.family<List<TenantCandidate>, String>((ref, id) => ref.watch(propertyRepositoryProvider).tenantCandidates(id));

/// Random key sent as `Idempotency-Key` so a retried or double-tapped payment
/// is charged once.
String newIdempotencyKey() {
  final r = Random.secure();
  return List.generate(24, (_) => r.nextInt(16).toRadixString(16)).join();
}

/// Starts a payment. Card and wallet details are never entered in the app:
/// the server returns a hosted checkout page on an allow-listed host, which
/// is opened in the browser; the server confirms the result via webhook and
/// the app polls the payment status.
class Checkout {
  Checkout(this._repo);
  final PaymentRepository _repo;

  Future<String> pay({required PaymentPurpose purpose, String? refId, String? packageId, required PaymentChannel channel, required String idempotencyKey}) async {
    final r = await _repo.start(purpose: purpose, refId: refId, packageId: packageId, channel: channel, idempotencyKey: idempotencyKey);
    return complete(r);
  }

  /// Opens the hosted page (if any) and waits for the server to confirm.
  /// Returns the payment id; an empty id means there was nothing to pay.
  Future<String> complete(PaymentResult r) async {
    final url = r.checkoutUrl;
    if (url != null) {
      if (!Env.isAllowedCheckout(url)) throw ApiException('Payment page could not be verified.');
      final opened = await launchUrl(url, mode: LaunchMode.externalApplication);
      if (!opened) throw ApiException('Could not open the payment page.');
      for (var i = 0; i < 40; i++) {
        await Future<void>.delayed(const Duration(seconds: 3));
        if (await _repo.isPaid(r.paymentId)) return r.paymentId;
      }
      throw ApiException('Payment not confirmed yet. If you were charged, it will update shortly.');
    }
    if (!await _repo.isPaid(r.paymentId)) throw ApiException('Payment was not completed.');
    return r.paymentId;
  }
}

final checkoutProvider = Provider<Checkout>((ref) => Checkout(ref.watch(paymentRepositoryProvider)));
