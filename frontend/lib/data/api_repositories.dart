import 'package:dio/dio.dart';
import 'package:image_picker/image_picker.dart';

import '../core/network/api_client.dart';
import '../core/network/api_exception.dart';
import '../core/security/token_store.dart';
import '../core/security/validators.dart';
import '../domain/models.dart';
import '../domain/property_draft.dart';
import 'api_mappers.dart';
import 'repositories.dart';

// Django REST implementations (base path /api/v1). Every id is checked before
// it goes into a URL, so a tampered deep link or notification payload cannot
// reach other endpoints.

String _id(String id) {
  if (!Validators.isSafeId(id)) throw ApiException('Invalid reference');
  return id;
}

int _intId(String id) => int.tryParse(_id(id)) ?? (throw ApiException('Invalid reference'));

Future<MultipartFile> _file(XFile f) => MultipartFile.fromFile(f.path, filename: f.name);

DateTime _today() {
  final n = DateTime.now();
  return DateTime(n.year, n.month, n.day);
}

// ================================================================ auth
class ApiAuthRepository implements AuthRepository {
  ApiAuthRepository(this._api, this._tokens);
  final ApiClient _api;
  final TokenStore _tokens;

  /// The code must be verified with the same purpose it was sent for.
  final Map<String, String> _purpose = {};

  static String _channel(String target) => target.contains('@') ? 'email' : 'phone';

  OtpChallenge _challenge(String target, Object? r) =>
      OtpChallenge(target: target, resendAfter: Duration(seconds: toInt(obj(r)['resend_after_seconds'], 60)));

  Future<NotificationPrefs> _prefs() async {
    try {
      return prefsFromApi(obj(await _api.get<dynamic>('/me/notification-settings/')));
    } on ApiException {
      return const NotificationPrefs();
    }
  }

  Future<AppUser> _me() async {
    final r = await Future.wait([_api.get<dynamic>('/me/'), _prefs()]);
    return userFromApi(obj(r[0]), r[1] as NotificationPrefs);
  }

  @override
  Future<OtpChallenge> signup({required String name, required String phone, required String email}) async {
    final r = await _api.post<dynamic>('/auth/signup/', data: {'full_name': name.trim(), 'phone': phone, 'email': email.trim().toLowerCase()});
    _purpose[phone] = 'signup';
    return _challenge(phone, r);
  }

  @override
  Future<OtpChallenge> sendOtp(String target) async {
    final purpose = _purpose[target] ?? 'login';
    final r = await _api.post<dynamic>('/auth/otp/send/', data: {'channel': _channel(target), 'destination': target, 'purpose': purpose});
    _purpose[target] = purpose;
    return _challenge(target, r);
  }

  @override
  Future<AppUser> verifyOtp({required String target, required String code}) async {
    final m = obj(await _api.post<dynamic>('/auth/otp/verify/',
        data: {'destination': target, 'purpose': _purpose[target] ?? 'login', 'code': code},),);
    await _tokens.save(access: str(m['access']), refresh: str(m['refresh']));
    _purpose.remove(target);
    return userFromApi(obj(m['user']), await _prefs());
  }

  @override
  Future<AppUser?> restoreSession() async {
    if (await _tokens.refresh() == null) return null;
    try {
      return await _me();
    } on ApiException catch (e) {
      if (e.isUnauthorized) {
        await _tokens.clear();
        return null;
      }
      rethrow;
    }
  }

  @override
  Future<void> logout() async {
    final refresh = await _tokens.refresh();
    try {
      if (refresh != null) await _api.post<dynamic>('/auth/logout/', data: {'refresh': refresh});
    } catch (_) {
      // Server-side blacklist is best effort; the local wipe always happens.
    } finally {
      await _tokens.clear();
    }
  }

  @override
  Future<AppUser> updatePrefs(NotificationPrefs prefs) async {
    final saved = prefsFromApi(obj(await _api.patch<dynamic>('/me/notification-settings/', data: prefsToApi(prefs))));
    return userFromApi(obj(await _api.get<dynamic>('/me/')), saved);
  }

  @override
  Future<OtpChallenge> requestContactChange({String? phone, String? email}) async {
    if (phone != null) return _challenge(phone, await _api.post<dynamic>('/me/phone/change/', data: {'phone': phone}));
    if (email != null) return _challenge(email, await _api.post<dynamic>('/me/email/change/', data: {'email': email}));
    throw ApiException('Enter a new phone number or email.');
  }

  @override
  Future<AppUser> confirmContactChange({required String target, required String code}) async {
    final isEmail = target.contains('@');
    await _api.post<dynamic>(isEmail ? '/me/email/verify/' : '/me/phone/verify/',
        data: {isEmail ? 'email' : 'phone': target, 'code': code},);
    return _me();
  }

  @override
  Future<AppUser> uploadAvatar(XFile file) async {
    await _api.put<dynamic>('/me/avatar/', data: FormData.fromMap({'file': await _file(file)}));
    return _me();
  }
}

// ================================================================ locations
/// Turns the city / area / society names typed in the app into database ids.
/// Results are cached for the life of the repository.
class _Locations {
  _Locations(this._api);
  final ApiClient _api;
  List<Map<String, dynamic>>? _cities;
  final Map<int, List<Map<String, dynamic>>> _areas = {};
  final Map<int, List<Map<String, dynamic>>> _societies = {};

  static String _norm(String s) => s.trim().toLowerCase().replaceAll(RegExp(r'\s+'), ' ');

  static Map<String, dynamic>? _pick(List<Map<String, dynamic>> rows, String name) {
    final n = _norm(name);
    final exact = rows.where((r) => _norm(str(r['name'])) == n);
    if (exact.isNotEmpty) return exact.first;
    final partial = rows.where((r) => _norm(str(r['name'])).contains(n)).toList();
    return partial.length == 1 ? partial.first : null;
  }

  Future<int> areaId(String city, String area) async {
    _cities ??= objs(await _api.get<dynamic>('/cities/'));
    final c = _pick(_cities!, city.isEmpty ? 'Lahore' : city);
    if (c == null) throw ApiException('Rent IO is not available in "$city" yet.', fieldErrors: {'city': 'Not available yet'});
    final cityId = toInt(c['id']);
    final areas = _areas[cityId] ??= objs(await _api.get<dynamic>('/cities/$cityId/areas/'));
    final a = _pick(areas, area);
    if (a == null) {
      throw ApiException('We could not find the area "$area" in ${str(c['name'])}. Check the spelling or choose a nearby area.',
          fieldErrors: {'area': 'Area not found'},);
    }
    return toInt(a['id']);
  }

  /// Null when the text is not a known society (it is then kept as the address).
  Future<int?> societyId(int areaId, String society) async {
    if (society.trim().isEmpty) return null;
    final rows = _societies[areaId] ??= objs(await _api.get<dynamic>('/areas/$areaId/societies/'));
    final n = _norm(society);
    return rows.where((r) => _norm(str(r['name'])) == n).map((r) => toInt(r['id'])).firstOrNull;
  }

  /// Requirement locations: any area name, matched through the search endpoint.
  Future<List<int>> areaIds(List<String> names) async {
    final ids = <int>{};
    for (final name in names) {
      if (name.trim().length < 2) continue;
      final hits = objs(await _api.get<dynamic>('/locations/search/', query: {'q': name.trim()})).where((h) => h['type'] == 'area').toList();
      final hit = hits.where((h) => _norm(str(h['name'])) == _norm(name)).firstOrNull ?? (hits.length == 1 ? hits.first : null);
      if (hit == null) throw ApiException('We could not find the area "$name". Check the spelling.', fieldErrors: {'locations': 'Area not found'});
      ids.add(toInt(hit['id']));
    }
    return ids.toList();
  }
}

// ================================================================ properties
class ApiPropertyRepository implements PropertyRepository {
  ApiPropertyRepository(this._api) : _places = _Locations(_api);
  final ApiClient _api;
  final _Locations _places;

  /// A retried "Submit" must not create a second draft or upload a photo twice.
  final Map<String, String> _draftFor = {};
  final Map<String, Set<String>> _uploaded = {};

  static const _submittable = {'draft', 'pending_payment', 'rejected'};

  @override
  Future<Paged<Property>> search(SearchFilters f, int page) async {
    final m = obj(await _api.get<dynamic>('/properties/', query: searchQuery(f, page)));
    return Paged(objs(m).map(propertyFromApi).toList(), hasMore: m['next'] != null);
  }

  /// Public listing, or one of mine that isn't live yet.
  @override
  Future<Property> get(String id) async {
    try {
      return propertyFromApi(obj(await _api.get<dynamic>('/properties/${_id(id)}/')));
    } on ApiException catch (e) {
      if (!e.isNotFound) rethrow;
      return propertyFromApi(obj(await _api.get<dynamic>('/me/properties/${_id(id)}/')));
    }
  }

  @override
  Future<String> revealPhone(String id) async =>
      str(obj(await _api.post<dynamic>('/properties/${_id(id)}/reveal-phone/'))['phone']);

  @override
  Future<void> setFavourite(String id, bool value) async {
    final path = '/me/favourites/${_id(id)}/';
    value ? await _api.put<dynamic>(path) : await _api.delete<dynamic>(path);
  }

  @override
  Future<List<Property>> favourites() async =>
      objs(await _api.get<dynamic>('/me/favourites/', query: {'page_size': 50})).map(propertyFromApi).toList();

  @override
  Future<List<Property>> myListings() async =>
      objs(await _api.get<dynamic>('/me/properties/', query: {'page_size': 50})).map(propertyFromApi).toList();

  @override
  Future<ListingQuote> quote() async => quoteFromApi(obj(await _api.get<dynamic>('/me/listing-fee/')));

  /// Post property / Edit: save the fields, sync photos and video, then submit
  /// for review when the listing isn't submitted yet. A returned payment means
  /// the listing fee must be paid on the hosted checkout page.
  @override
  Future<SaveResult> save(PropertyDraft d, {required String idempotencyKey, PaymentChannel? channel}) async {
    final areaId = await _places.areaId(d.city, d.area);
    final societyId = await _places.societyId(areaId, d.society);

    var id = d.editingId ?? _draftFor[idempotencyKey];
    Map<String, dynamic> listing;
    if (id == null) {
      listing = obj(await _api.post<dynamic>('/me/properties/',
          data: draftToApi(d, areaId: areaId, societyId: societyId, includeType: true), idempotencyKey: idempotencyKey,),);
      id = str(listing['public_id']);
      _draftFor[idempotencyKey] = id;
    } else {
      final current = obj(await _api.get<dynamic>('/me/properties/${_id(id)}/'));
      listing = obj(await _api.patch<dynamic>('/me/properties/${_id(id)}/',
          data: draftToApi(d, areaId: areaId, societyId: societyId, includeType: current['status'] == 'draft'),),);
    }

    listing = await _syncMedia(id, listing, d, idempotencyKey);

    PaymentResult? payment;
    if (_submittable.contains(listing['status'])) {
      final r = obj(await _api.post<dynamic>('/me/properties/${_id(id)}/submit/',
          data: {if (channel != null) 'payment_method': channel.name}, idempotencyKey: idempotencyKey,),);
      payment = _paymentResult(r['payment']);
      listing = obj(await _api.get<dynamic>('/me/properties/${_id(id)}/'));
    }
    _draftFor.remove(idempotencyKey);
    _uploaded.remove(idempotencyKey);
    return SaveResult(property: propertyFromApi(listing), payment: payment);
  }

  /// Deletes server photos/video the user removed, then uploads new files.
  Future<Map<String, dynamic>> _syncMedia(String id, Map<String, dynamic> listing, PropertyDraft d, String key) async {
    final base = '/me/properties/${_id(id)}/media/';
    final keep = d.existingPhotos.toSet();
    for (final m in objs(listing['media'])) {
      final url = mediaUrl(m['url']);
      final removed = m['media_type'] == 'photo' ? !keep.contains(url) : (d.existingVideo == null || d.video != null);
      if (removed) await _api.delete<dynamic>('$base${toInt(m['id'])}/');
    }
    final done = _uploaded.putIfAbsent(key, () => <String>{});
    Future<void> upload(String type, XFile f) async {
      if (done.contains(f.path)) return;
      await _api.post<dynamic>(base, data: FormData.fromMap({'media_type': type, 'file': await _file(f)}));
      done.add(f.path);
    }

    for (final f in d.newPhotos) {
      await upload('photo', f);
    }
    if (d.video != null) await upload('video', d.video!);
    return obj(await _api.get<dynamic>('/me/properties/${_id(id)}/'));
  }

  @override
  Future<void> setAvailable(String id, bool available) async =>
      _api.post<dynamic>('/me/properties/${_id(id)}/availability/', data: {'available': available});

  @override
  Future<List<BoostPackage>> boostPackages() async =>
      objs(await _api.get<dynamic>('/pricing-plans/', query: {'kind': 'boost'})).map(boostFromApi).toList();

  @override
  Future<List<TenantCandidate>> tenantCandidates(String propertyId) async =>
      objs(await _api.get<dynamic>('/me/properties/${_id(propertyId)}/tenant-candidates/')).map(candidateFromApi).toList();

  @override
  Future<void> markRented({required String propertyId, required String tenantId, required int rent, required int dueDay, required DateTime start}) async {
    await _api.post<dynamic>('/me/properties/${_id(propertyId)}/tenancies/', data: {
      'visit_request_id': _intId(tenantId),
      'monthly_rent': rent,
      'due_day': dueDay,
      'start_month': monthKey(start),
    },);
  }
}

// ================================================================ payments
PaymentResult? _paymentResult(Object? p) {
  final m = obj(p);
  if (m.isEmpty) return null;
  final url = Uri.tryParse(str(obj(m['checkout'])['url']));
  return PaymentResult(paymentId: str(m['public_id']), checkoutUrl: url != null && url.hasScheme ? url : null);
}

class ApiPaymentRepository implements PaymentRepository {
  ApiPaymentRepository(this._api);
  final ApiClient _api;

  @override
  Future<PaymentResult> start({required PaymentPurpose purpose, String? refId, String? packageId, required PaymentChannel channel, required String idempotencyKey}) async {
    if (refId == null) throw ApiException('Choose a listing first.');
    final base = '/me/properties/${_id(refId)}';
    final r = switch (purpose) {
      PaymentPurpose.boost => await _api.post<dynamic>('$base/boosts/',
          data: {'plan_code': _id(packageId ?? ''), 'payment_method': channel.name}, idempotencyKey: idempotencyKey,),
      PaymentPurpose.listingFee =>
        obj(await _api.post<dynamic>('$base/submit/', data: {'payment_method': channel.name}, idempotencyKey: idempotencyKey))['payment'],
    };
    // Nothing to pay (free listing or fee already paid): report an empty id.
    return _paymentResult(r) ?? const PaymentResult(paymentId: '');
  }

  @override
  Future<bool> isPaid(String paymentId) async {
    if (paymentId.isEmpty) return true;
    final status = obj(await _api.get<dynamic>('/payments/${_id(paymentId)}/'))['status'];
    if (status == 'failed') throw ApiException('The payment failed. You have not been charged.');
    return status == 'succeeded';
  }
}

// ================================================================ requirements
class ApiRequirementRepository implements RequirementRepository {
  ApiRequirementRepository(this._api) : _places = _Locations(_api);
  final ApiClient _api;
  final _Locations _places;

  @override
  Future<List<Requirement>> list() async => objs(await _api.get<dynamic>('/requirements/')).map(requirementFromApi).toList();

  @override
  Future<Requirement> save(Requirement r, {String? id}) async {
    final body = requirementToApi(r, await _places.areaIds(r.locations));
    final res = id == null
        ? await _api.post<dynamic>('/requirements/', data: body)
        : await _api.patch<dynamic>('/requirements/${_intId(id)}/', data: body);
    return requirementFromApi(obj(res));
  }

  @override
  Future<void> setActive(String id, bool active) async =>
      _api.patch<dynamic>('/requirements/${_intId(id)}/', data: {'status': active ? 'active' : 'paused'});

  @override
  Future<void> delete(String id) async => _api.delete<dynamic>('/requirements/${_intId(id)}/');
}

// ================================================================ visits
class ApiVisitRepository implements VisitRepository {
  ApiVisitRepository(this._api);
  final ApiClient _api;

  @override
  Future<void> request({required DateTime date, required TimeSlot slot, required String note, required String propertyId}) async {
    await _api.post<dynamic>('/properties/${_id(propertyId)}/visit-requests/',
        data: {'preferred_date': dateKey(date), 'preferred_slot': slot.name, 'note': note},);
  }

  @override
  Future<List<VisitRequest>> forProperty(String propertyId) async => objs(
          await _api.get<dynamic>('/me/properties/${_id(propertyId)}/visit-requests/', query: {'page_size': 50}),)
      .map(visitFromApi)
      .toList();

  /// My latest open request for this listing (newest first from the API).
  @override
  Future<VisitRequest?> myRequest(String propertyId) async {
    final mine = objs(await _api.get<dynamic>('/me/visit-requests/', query: {'page_size': 50}))
        .where((v) => obj(v['property'])['public_id'] == propertyId)
        .toList();
    if (mine.isEmpty) return null;
    final open = mine.where((v) => v['status'] == 'requested' || v['status'] == 'scheduled');
    return visitFromApi(open.isNotEmpty ? open.first : mine.first);
  }

  @override
  Future<void> schedule(String id, DateTime at) async =>
      _api.post<dynamic>('/visit-requests/${_intId(id)}/schedule/', data: {'scheduled_at': at.toUtc().toIso8601String()});

  @override
  Future<void> decline(String id) async => _api.post<dynamic>('/visit-requests/${_intId(id)}/decline/');

  @override
  Future<void> cancel(String id) async => _api.post<dynamic>('/visit-requests/${_intId(id)}/cancel/');
}

// ================================================================ rent
class ApiRentRepository implements RentRepository {
  ApiRentRepository(this._api);
  final ApiClient _api;

  Future<Map<String, dynamic>> _raw(String id) async => obj(await _api.get<dynamic>('/tenancies/${_intId(id)}/'));

  int _installment(Map<String, dynamic> t, DateTime month) =>
      installmentFor(t, month) ?? (throw ApiException('That month is not part of this rent record.'));

  /// Rented by me + my tenants. The list has no months, so each record's
  /// detail is loaded (people have only a few tenancies).
  @override
  Future<List<Rental>> rentals() async {
    final lists = await Future.wait([
      _api.get<dynamic>('/me/tenancies/', query: {'role': 'tenant', 'page_size': 50}),
      _api.get<dynamic>('/me/tenancies/', query: {'role': 'landlord', 'page_size': 50}),
    ]);
    final ids = {for (final l in lists) ...objs(l).map((t) => str(t['id']))};
    return Future.wait(ids.map(get));
  }

  @override
  Future<Rental> get(String id) async => rentalFromApi(await _raw(id));

  Future<Rental> _pay(String rentalId, DateTime month, Map<String, dynamic> fields) async {
    final inst = _installment(await _raw(rentalId), month);
    await _api.post<dynamic>('/installments/$inst/payments/', data: FormData.fromMap({'paid_on': dateKey(_today()), ...fields}));
    return get(rentalId);
  }

  @override
  Future<Rental> payOnline(String rentalId, DateTime month, XFile receipt) async =>
      _pay(rentalId, month, {'method': 'online', 'receipt': await _file(receipt)});

  @override
  Future<Rental> payCash(String rentalId, DateTime month) => _pay(rentalId, month, {'method': 'cash'});

  Future<Rental> _decide(String rentalId, DateTime month, String action) async {
    final payment = pendingPaymentFor(await _raw(rentalId), month) ?? (throw ApiException('There is no payment waiting for you to confirm.'));
    await _api.post<dynamic>('/rent-payments/$payment/$action/');
    return get(rentalId);
  }

  @override
  Future<Rental> confirm(String rentalId, DateTime month) => _decide(rentalId, month, 'confirm');

  @override
  Future<Rental> reject(String rentalId, DateTime month) => _decide(rentalId, month, 'reject');

  @override
  Future<void> remind(String rentalId) async {
    final inst = intOrNull(obj((await _raw(rentalId))['current'])['installment_id']);
    if (inst == null) throw ApiException('No rent is due right now.');
    await _api.post<dynamic>('/installments/$inst/remind/');
  }
}

// ================================================================ chat
class ApiChatRepository implements ChatRepository {
  ApiChatRepository(this._api);
  final ApiClient _api;

  @override
  Future<List<ChatThread>> threads() async =>
      objs(await _api.get<dynamic>('/conversations/', query: {'page_size': 50})).map(threadFromApi).toList();

  @override
  Future<ChatThread> thread(String id) async => threadFromApi(obj(await _api.get<dynamic>('/conversations/${_intId(id)}/')));

  /// Latest 50 messages, oldest first for the chat view; marks them read.
  @override
  Future<List<ChatMessage>> messages(String threadId) async {
    final id = _intId(threadId);
    final page = objs(await _api.get<dynamic>('/conversations/$id/messages/', query: {'page_size': 50}));
    final list = page.map(messageFromApi).toList().reversed.toList();
    if (list.any((m) => !m.mine)) {
      _api.post<dynamic>('/conversations/$id/read/').ignore(); // best effort
    }
    return list;
  }

  @override
  Future<ChatMessage> send(String threadId, String text) async =>
      messageFromApi(obj(await _api.post<dynamic>('/conversations/${_intId(threadId)}/messages/', data: {'body': text})));

  @override
  Future<String> openThread(String propertyId) async =>
      str(obj(await _api.post<dynamic>('/conversations/', data: {'property_id': _id(propertyId)}))['id']);
}

// ================================================================ notifications
class ApiNotificationRepository implements NotificationRepository {
  ApiNotificationRepository(this._api);
  final ApiClient _api;

  @override
  Future<List<AppNotification>> list() async =>
      objs(await _api.get<dynamic>('/notifications/', query: {'page_size': 50})).map(notificationFromApi).toList();

  @override
  Future<void> markRead(String id) async => _api.post<dynamic>('/notifications/${_intId(id)}/read/');
}

// ================================================================ reports
class ApiReportRepository implements ReportRepository {
  ApiReportRepository(this._api);
  final ApiClient _api;

  @override
  Future<void> submit({required ReportReason reason, required String details, String? propertyId}) async {
    await _api.post<dynamic>('/reports/', data: {
      'reason': reportReasonToApi(reason),
      'details': details,
      if (propertyId != null) 'property_id': _id(propertyId),
    },);
  }
}
