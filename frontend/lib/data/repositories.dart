import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:image_picker/image_picker.dart';

import '../core/config/env.dart';
import '../core/network/api_client.dart';
import '../core/security/token_store.dart';
import '../domain/models.dart';
import '../domain/property_draft.dart';
import '../features/auth/auth_controller.dart';
import 'api_repositories.dart';
import 'mock_repositories.dart';

// Repository contracts. The UI depends only on these; the implementation is
// the Django REST API, or the in-memory mock when USE_MOCK=true.

class OtpChallenge {
  const OtpChallenge({required this.target, required this.resendAfter});
  final String target;
  final Duration resendAfter;
}

abstract class AuthRepository {
  Future<OtpChallenge> signup({required String name, required String phone, required String email});
  Future<OtpChallenge> sendOtp(String target);
  Future<AppUser> verifyOtp({required String target, required String code});
  Future<AppUser?> restoreSession();
  Future<void> logout();
  Future<AppUser> updatePrefs(NotificationPrefs prefs);
  Future<OtpChallenge> requestContactChange({String? phone, String? email});
  Future<AppUser> confirmContactChange({required String target, required String code});
  Future<AppUser> uploadAvatar(XFile file);
}

abstract class PropertyRepository {
  Future<Paged<Property>> search(SearchFilters f, int page);
  Future<Property> get(String id);
  Future<String> revealPhone(String id);
  Future<void> setFavourite(String id, bool value);
  Future<List<Property>> favourites();
  Future<List<Property>> myListings();
  Future<ListingQuote> quote();
  /// Saves the wizard and submits it for review when needed. A returned
  /// [SaveResult.payment] means the listing fee is still to be paid.
  Future<SaveResult> save(PropertyDraft draft, {required String idempotencyKey, PaymentChannel? channel});
  Future<void> setAvailable(String id, bool available);
  Future<List<BoostPackage>> boostPackages();
  Future<List<TenantCandidate>> tenantCandidates(String propertyId);
  Future<void> markRented({required String propertyId, required String tenantId, required int rent, required int dueDay, required DateTime start});
}

enum PaymentPurpose { listingFee, boost }

class PaymentResult {
  const PaymentResult({required this.paymentId, this.checkoutUrl});
  final String paymentId;
  /// Hosted checkout page for wallets/cards. Null when already paid.
  final Uri? checkoutUrl;
}

class SaveResult {
  const SaveResult({required this.property, this.payment});
  final Property property;
  final PaymentResult? payment;
}

abstract class PaymentRepository {
  Future<PaymentResult> start({required PaymentPurpose purpose, String? refId, String? packageId, required PaymentChannel channel, required String idempotencyKey});
  Future<bool> isPaid(String paymentId);
}

abstract class RequirementRepository {
  Future<List<Requirement>> list();
  Future<Requirement> save(Requirement r, {String? id});
  Future<void> setActive(String id, bool active);
  Future<void> delete(String id);
}

abstract class VisitRepository {
  Future<void> request({required String propertyId, required DateTime date, required TimeSlot slot, required String note});
  Future<List<VisitRequest>> forProperty(String propertyId);
  Future<VisitRequest?> myRequest(String propertyId);
  Future<void> schedule(String id, DateTime at);
  Future<void> decline(String id);
  Future<void> cancel(String id);
}

abstract class RentRepository {
  Future<List<Rental>> rentals();
  Future<Rental> get(String id);
  Future<Rental> payOnline(String rentalId, DateTime month, XFile receipt);
  Future<Rental> payCash(String rentalId, DateTime month);
  Future<Rental> confirm(String rentalId, DateTime month);
  Future<Rental> reject(String rentalId, DateTime month);
  Future<void> remind(String rentalId);
}

abstract class ChatRepository {
  Future<List<ChatThread>> threads();
  Future<ChatThread> thread(String id);
  Future<List<ChatMessage>> messages(String threadId);
  Future<ChatMessage> send(String threadId, String text);
  Future<String> openThread(String propertyId);
}

abstract class NotificationRepository {
  Future<List<AppNotification>> list();
  Future<void> markRead(String id);
}

abstract class ReportRepository {
  Future<void> submit({required ReportReason reason, required String details, String? propertyId});
}

// ------------------------------------------------------------ providers
final tokenStoreProvider = Provider<TokenStore>((ref) => TokenStore());

final apiClientProvider = Provider<ApiClient>((ref) => ApiClient(
      tokens: ref.watch(tokenStoreProvider),
      onSessionExpired: () => ref.read(authControllerProvider.notifier).sessionExpired(),
    ),);

final _mock = Provider<MockBackend>((ref) => MockBackend());

final authRepositoryProvider = Provider<AuthRepository>((ref) =>
    Env.useMock ? MockAuthRepository(ref.watch(_mock), ref.watch(tokenStoreProvider)) : ApiAuthRepository(ref.watch(apiClientProvider), ref.watch(tokenStoreProvider)),);
final propertyRepositoryProvider = Provider<PropertyRepository>((ref) =>
    Env.useMock ? MockPropertyRepository(ref.watch(_mock)) : ApiPropertyRepository(ref.watch(apiClientProvider)),);
final paymentRepositoryProvider = Provider<PaymentRepository>((ref) =>
    Env.useMock ? MockPaymentRepository() : ApiPaymentRepository(ref.watch(apiClientProvider)),);
final requirementRepositoryProvider = Provider<RequirementRepository>((ref) =>
    Env.useMock ? MockRequirementRepository(ref.watch(_mock)) : ApiRequirementRepository(ref.watch(apiClientProvider)),);
final visitRepositoryProvider = Provider<VisitRepository>((ref) =>
    Env.useMock ? MockVisitRepository(ref.watch(_mock)) : ApiVisitRepository(ref.watch(apiClientProvider)),);
final rentRepositoryProvider = Provider<RentRepository>((ref) =>
    Env.useMock ? MockRentRepository(ref.watch(_mock)) : ApiRentRepository(ref.watch(apiClientProvider)),);
final chatRepositoryProvider = Provider<ChatRepository>((ref) =>
    Env.useMock ? MockChatRepository(ref.watch(_mock)) : ApiChatRepository(ref.watch(apiClientProvider)),);
final notificationRepositoryProvider = Provider<NotificationRepository>((ref) =>
    Env.useMock ? MockNotificationRepository(ref.watch(_mock)) : ApiNotificationRepository(ref.watch(apiClientProvider)),);
final reportRepositoryProvider = Provider<ReportRepository>((ref) =>
    Env.useMock ? MockReportRepository() : ApiReportRepository(ref.watch(apiClientProvider)),);
