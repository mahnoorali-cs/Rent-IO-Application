import 'dart:math';

import 'package:image_picker/image_picker.dart';

import '../core/network/api_exception.dart';
import '../core/security/token_store.dart';
import '../domain/models.dart';
import '../domain/property_draft.dart';
import 'repositories.dart';

// In-memory backend used when USE_MOCK=true, so the whole app can be run and
// demoed before the Django API is live. Mirrors the API's rules (roles,
// statuses, validation) so screens behave the same against the real server.

const _img = 'asset:assets/images/';
const tourVideo = 'asset:assets/video/tour.mp4';

Future<void> _lag([int ms = 350]) => Future<void>.delayed(Duration(milliseconds: ms));

class MockBackend {
  MockBackend() {
    _seed();
  }

  final _rng = Random.secure();
  String newId() => List.generate(12, (_) => 'abcdefghijkmnpqrstuvwxyz23456789'[_rng.nextInt(32)]).join();

  AppUser me = const AppUser(id: 'u_me', name: 'Sara Khan', phone: '+923001234567', email: 'sara@email.com');
  final properties = <String, Property>{};
  final favourites = <String>{};
  final requirements = <String, Requirement>{};
  final visits = <String, VisitRequest>{};
  final rentals = <String, Rental>{};
  final threads = <String, ChatThread>{};
  final messages = <String, List<ChatMessage>>{};
  final notifications = <AppNotification>[];
  int listingCount = 1;

  void _seed() {
    final now = DateTime.now();
    Property p(String id, PropertyType t, String title, int rent, double size, SizeUnit u, String area, String photo,
            {String owner = 'u_ahmed', String ownerName = 'Ahmed Raza', ListingStatus status = ListingStatus.approved, MatchInfo match = const MatchInfo(MatchKind.none), int? beds, int? baths, int? portions, int? storeys, RentMode mode = RentMode.whole, String? portion, String? room, String? floor, int? floorNo, DateTime? boosted, String? reason, int days = 1, List<String>? photos,}) =>
        Property(
          id: id, ownerId: owner, ownerName: ownerName, type: t, title: title, rent: rent, sizeValue: size, sizeUnit: u, city: 'Lahore', area: area,
          description: 'Well maintained, separate meters, near main road and markets. Family-friendly neighbourhood.',
          bedrooms: beds, bathrooms: baths, portions: portions, storeys: storeys, rentMode: mode, portionLabel: portion, roomType: room,
          floorLevel: floor, floorNumber: floorNo, parking: true, photos: photos ?? ['$_img$photo.jpg', '${_img}living.jpg', '${_img}bedroom.jpg', '${_img}kitchen.jpg'],
          videoUrl: tourVideo, status: status, match: match, boostedUntil: boosted, rejectReason: reason, createdAt: now.subtract(Duration(days: days)),
        );
    for (final x in [
      p('p_h1', PropertyType.house, '5 Marla house · lower portion', 38000, 5, SizeUnit.marla, 'Johar Town', 'house1', beds: 3, baths: 2, portions: 2, storeys: 2, mode: RentMode.portion, portion: 'Lower portion', match: const MatchInfo(MatchKind.exact), days: 1),
      p('p_h2', PropertyType.house, '5 Marla house · whole', 42000, 5, SizeUnit.marla, 'Wapda Town', 'house2', beds: 4, baths: 3, portions: 2, storeys: 2, match: const MatchInfo(MatchKind.partial, 'Rent PKR 2,000 above your budget (max 40,000)'), days: 2),
      p('p_fl', PropertyType.flat, '2 bed flat, Gulberg III', 60000, 1100, SizeUnit.sqft, 'Gulberg III', 'flat', beds: 2, baths: 2, floorNo: 4, boosted: now.add(const Duration(days: 5)), days: 3),
      p('p_hr', PropertyType.hostelRoom, 'Single room, boys hostel', 15000, 120, SizeUnit.sqft, 'Model Town', 'room', room: 'Single room', baths: 1, days: 4),
      p('p_s1', PropertyType.shop, 'Shop, Liberty Market', 120000, 400, SizeUnit.sqft, 'Gulberg', 'shop1', owner: 'u_me', ownerName: 'Sara Khan', floor: 'Ground floor', days: 5, photos: ['${_img}shop1.jpg']),
      p('p_s2', PropertyType.shop, 'Shop, Hall Road', 80000, 250, SizeUnit.sqft, 'Hall Road', 'shop2', floor: 'First floor', days: 6, photos: ['${_img}shop2.jpg']),
      p('p_my1', PropertyType.house, '5 Marla house (whole), Model Town', 55000, 5, SizeUnit.marla, 'Model Town', 'house2', owner: 'u_me', ownerName: 'Sara Khan', status: ListingStatus.rented, beds: 4, baths: 3, portions: 2, storeys: 2, days: 160),
      p('p_my2', PropertyType.hostelRoom, 'Single hostel room, Model Town', 14000, 110, SizeUnit.sqft, 'Model Town', 'room', owner: 'u_me', ownerName: 'Sara Khan', status: ListingStatus.rejected, reason: 'Photos are blurry. Please upload clear photos.', room: 'Single room', days: 8),
    ]) {
      properties[x.id] = x;
    }
    favourites.add('p_h1');
    requirements['r1'] = const Requirement(id: 'r1', type: PropertyType.house, locations: ['Johar Town', 'Wapda Town'], sizeMin: 5, sizeMax: 10, portions: 2, bedrooms: 3, budgetMin: 30000, budgetMax: 40000, exactMatches: 1, partialMatches: 1);
    requirements['r2'] = const Requirement(id: 'r2', type: PropertyType.shop, locations: ['Gulberg'], sizeMin: 200, sizeMax: 500, unit: SizeUnit.sqft, budgetMin: 80000, budgetMax: 150000, active: false);
    final sat = now.add(Duration(days: (DateTime.saturday - now.weekday) % 7 + 1));
    visits['v1'] = VisitRequest(id: 'v1', propertyId: 'p_s1', propertyTitle: 'Shop, Liberty Market', requesterName: 'Usman Tariq', preferredDate: sat, slot: TimeSlot.afternoon);
    visits['v2'] = VisitRequest(id: 'v2', propertyId: 'p_s1', propertyTitle: 'Shop, Liberty Market', requesterName: 'Hamza Ali', preferredDate: sat.subtract(const Duration(days: 1)), slot: TimeSlot.evening, status: VisitStatus.scheduled, scheduledAt: DateTime(sat.year, sat.month, sat.day - 1, 17));
    final start = DateTime(now.year, now.month - 5);
    List<RentMonth> months(PaymentStatus current, {PayMethod? m}) => [
          for (var i = 0; i < 12; i++)
            RentMonth(
              month: DateTime(start.year, start.month + i),
              status: i < 5 ? PaymentStatus.paid : (i == 5 ? current : PaymentStatus.upcoming),
              method: i < 5 ? (i.isEven ? PayMethod.online : PayMethod.cash) : (i == 5 ? m : null),
              paidOn: i < 5 ? DateTime(start.year, start.month + i, 4) : null,
            ),
        ];
    rentals['rt_l'] = Rental(id: 'rt_l', propertyId: 'p_my1', propertyTitle: '5 Marla house (whole), Model Town', propertyPhoto: '${_img}house2.jpg', role: RentRole.landlord, otherPartyName: 'Bilal Ahmed', monthlyRent: 55000, dueDay: 5, months: months(PaymentStatus.awaiting, m: PayMethod.cash), since: start);
    rentals['rt_t'] = Rental(id: 'rt_t', propertyId: 'p_fl', propertyTitle: '2 bed flat, Gulberg III', propertyPhoto: '${_img}flat.jpg', role: RentRole.tenant, otherPartyName: 'Ahmed Raza', monthlyRent: 60000, dueDay: 5, months: months(PaymentStatus.due), since: start);
    threads['c1'] = ChatThread(id: 'c1', otherName: 'Ahmed Raza', otherRole: 'Landlord', propertyId: 'p_h1', propertyTitle: '5 Marla house, Johar Town', propertyPhoto: '${_img}house1.jpg', propertyRent: 38000, lastMessage: 'Saturday 4 pm works.', updatedAt: now.subtract(const Duration(minutes: 20)), unread: 2);
    threads['c2'] = ChatThread(id: 'c2', otherName: 'Usman Tariq', otherRole: 'Customer', propertyId: 'p_s1', propertyTitle: 'Shop, Liberty Market', propertyPhoto: '${_img}shop1.jpg', propertyRent: 120000, lastMessage: 'Is it still available?', updatedAt: now.subtract(const Duration(hours: 1)), unread: 1);
    messages['c1'] = [
      ChatMessage(id: 'm1', text: 'Salam, is the house still available?', mine: true, sentAt: now.subtract(const Duration(hours: 2))),
      ChatMessage(id: 'm2', text: 'Yes, it is available from January.', mine: false, sentAt: now.subtract(const Duration(hours: 2))),
      ChatMessage(id: 'm3', text: 'Can we visit on Saturday?', mine: true, sentAt: now.subtract(const Duration(hours: 1))),
      ChatMessage(id: 'm4', text: 'Saturday 4 pm works. Send a visit request in the app.', mine: false, sentAt: now.subtract(const Duration(minutes: 20))),
    ];
    messages['c2'] = [ChatMessage(id: 'm5', text: 'Is it still available?', mine: false, sentAt: now.subtract(const Duration(hours: 1)))];
    notifications.addAll([
      AppNotification(id: 'n1', kind: NotificationKind.match, title: 'New exact match', body: '5 Marla house, Johar Town matches “House, Johar Town”', targetId: 'p_h1', createdAt: now.subtract(const Duration(minutes: 2))),
      AppNotification(id: 'n2', kind: NotificationKind.visit, title: 'Visit request', body: 'Usman wants to visit your shop in Liberty Market', targetId: 'p_s1', createdAt: now.subtract(const Duration(hours: 1))),
      AppNotification(id: 'n3', kind: NotificationKind.listing, title: 'Listing approved', body: 'Shop, Liberty Market is now live', targetId: 'p_s1', createdAt: now.subtract(const Duration(hours: 3)), read: true),
      AppNotification(id: 'n4', kind: NotificationKind.payment, title: 'Confirm cash payment', body: 'Bilal marked this month’s rent as paid in cash', targetId: 'rt_l', createdAt: now.subtract(const Duration(days: 1))),
      AppNotification(id: 'n5', kind: NotificationKind.message, title: 'New message', body: 'Ahmed Raza: Saturday 4 pm works.', targetId: 'c1', createdAt: now.subtract(const Duration(days: 1)), read: true),
    ]);
  }

  Property withFav(Property p) => p.copyWith(isFavourite: favourites.contains(p.id));
}

class MockAuthRepository implements AuthRepository {
  MockAuthRepository(this._b, this._tokens);
  final MockBackend _b;
  final TokenStore _tokens;
  static const _code = '123456';

  @override
  Future<OtpChallenge> signup({required String name, required String phone, required String email}) async {
    await _lag();
    _b.me = _b.me.copyWith(name: name, phone: phone, email: email);
    return OtpChallenge(target: phone, resendAfter: const Duration(seconds: 60));
  }

  @override
  Future<OtpChallenge> sendOtp(String target) async {
    await _lag();
    return OtpChallenge(target: target, resendAfter: const Duration(seconds: 60));
  }

  @override
  Future<AppUser> verifyOtp({required String target, required String code}) async {
    await _lag();
    if (code != _code) throw ApiException('Incorrect code. Demo code is 123456.', statusCode: 400);
    await _tokens.save(access: 'mock-access-${_b.newId()}', refresh: 'mock-refresh-${_b.newId()}');
    return _b.me;
  }

  @override
  Future<AppUser?> restoreSession() async => await _tokens.refresh() == null ? null : _b.me;

  @override
  Future<void> logout() => _tokens.clear();

  @override
  Future<AppUser> updatePrefs(NotificationPrefs prefs) async {
    await _lag(200);
    return _b.me = _b.me.copyWith(prefs: prefs);
  }

  @override
  Future<OtpChallenge> requestContactChange({String? phone, String? email}) async {
    await _lag();
    return OtpChallenge(target: phone ?? email!, resendAfter: const Duration(seconds: 60));
  }

  @override
  Future<AppUser> confirmContactChange({required String target, required String code}) async {
    await _lag();
    if (code != _code) throw ApiException('Incorrect code. Demo code is 123456.', statusCode: 400);
    return _b.me = target.contains('@') ? _b.me.copyWith(email: target) : _b.me.copyWith(phone: target);
  }

  @override
  Future<AppUser> uploadAvatar(XFile file) async {
    await _lag();
    return _b.me = _b.me.copyWith(avatarUrl: file.path);
  }
}

class MockPropertyRepository implements PropertyRepository {
  MockPropertyRepository(this._b);
  final MockBackend _b;

  Property _get(String id) => _b.properties[id] ?? (throw ApiException('Not found. It may have been removed.', statusCode: 404));

  @override
  Future<Paged<Property>> search(SearchFilters f, int page) async {
    await _lag();
    final q = f.query.toLowerCase();
    final list = _b.properties.values.where((p) {
      if (p.status != ListingStatus.approved || p.ownerId == _b.me.id) return false;
      if (p.category != f.category) return false;
      if (f.type != null && p.type != f.type) return false;
      if (q.isNotEmpty && !'${p.title} ${p.location}'.toLowerCase().contains(q)) return false;
      if (f.area.isNotEmpty && !p.area.toLowerCase().contains(f.area.toLowerCase())) return false;
      if (f.rentMin != null && p.rent < f.rentMin!) return false;
      if (f.rentMax != null && p.rent > f.rentMax! * 1.1) return false;
      if (f.sizeMin != null && p.sizeSqft < f.sizeMin! * f.unit.toSqft) return false;
      if (f.sizeMax != null && p.sizeSqft > f.sizeMax! * f.unit.toSqft) return false;
      if (f.bedrooms != null && (p.bedrooms ?? 0) < f.bedrooms!) return false;
      if (f.portions != null && p.portions != f.portions) return false;
      if (f.roomType != null && p.roomType != f.roomType) return false;
      if (f.floorLevel != null && p.floorLevel != f.floorLevel) return false;
      if (f.furnishing != null && p.furnishing != f.furnishing) return false;
      if (f.parking && !p.parking) return false;
      return true;
    }).map(_b.withFav).toList();
    int cmp(Property a, Property b) => switch (f.sort) {
          SortOrder.priceLow => a.rent.compareTo(b.rent),
          SortOrder.priceHigh => b.rent.compareTo(a.rent),
          SortOrder.newest => b.createdAt.compareTo(a.createdAt),
          SortOrder.oldest => a.createdAt.compareTo(b.createdAt),
          SortOrder.sizeSmall => a.sizeSqft.compareTo(b.sizeSqft),
          SortOrder.sizeLarge => b.sizeSqft.compareTo(a.sizeSqft),
        };
    list.sort((a, b) => a.isBoosted != b.isBoosted ? (a.isBoosted ? -1 : 1) : cmp(a, b));
    return Paged(page == 1 ? list : const [], hasMore: false);
  }

  @override
  Future<Property> get(String id) async {
    await _lag(250);
    return _b.withFav(_get(id));
  }

  @override
  Future<String> revealPhone(String id) async {
    await _lag(250);
    _get(id);
    return '+92 321 7654321';
  }

  @override
  Future<void> setFavourite(String id, bool value) async {
    await _lag(200);
    _get(id);
    value ? _b.favourites.add(id) : _b.favourites.remove(id);
  }

  @override
  Future<List<Property>> favourites() async {
    await _lag();
    return _b.favourites.where(_b.properties.containsKey).map((id) => _b.withFav(_b.properties[id]!)).toList();
  }

  @override
  Future<List<Property>> myListings() async {
    await _lag();
    return _b.properties.values.where((p) => p.ownerId == _b.me.id).toList()..sort((a, b) => b.createdAt.compareTo(a.createdAt));
  }

  @override
  Future<ListingQuote> quote() async {
    await _lag(200);
    return ListingQuote(fee: _b.listingCount >= 1 ? 500 : 0, freeUsed: _b.listingCount >= 1);
  }

  @override
  Future<SaveResult> save(PropertyDraft d, {required String idempotencyKey, PaymentChannel? channel}) async {
    await _lag(700);
    final f = d.toFields();
    final id = d.editingId ?? 'p_${_b.newId()}';
    final title = switch (d.type) {
      PropertyType.house => '${d.sizeValue} ${d.unit.label} house · ${d.rentMode == RentMode.whole ? 'whole' : d.portionLabel.toLowerCase()}',
      PropertyType.hostelRoom => '${d.roomType}, ${d.area}',
      PropertyType.flat => '${d.bedrooms} bed flat, ${d.area}',
      PropertyType.shop => 'Shop, ${d.area}',
    };
    final p = Property(
      id: id, ownerId: _b.me.id, ownerName: _b.me.name, type: d.type, title: title, rent: f['rent'] as int, sizeValue: (f['size_value'] as num).toDouble(),
      sizeUnit: d.unit, city: d.city, area: d.area, society: d.society, description: d.description, bedrooms: int.tryParse(d.bedrooms),
      bathrooms: int.tryParse(d.bathrooms), portions: d.portionsInHouse, storeys: d.storeys, rentMode: d.rentMode, portionLabel: d.portionLabel,
      floorNumber: int.tryParse(d.floorNumber), furnishing: d.furnishing, parking: d.parking, showPhone: d.showPhone,
      photos: [...d.existingPhotos, for (final x in d.newPhotos) x.path], videoUrl: d.video?.path ?? d.existingVideo,
      status: ListingStatus.pending, createdAt: DateTime.now(),
    );
    final fee = d.editingId == null && _b.listingCount >= 1;
    _b.properties[id] = p;
    if (d.editingId == null) _b.listingCount++;
    // The mock "charges" instantly: a payment without a checkout page.
    return SaveResult(property: p, payment: fee ? PaymentResult(paymentId: 'pay_$idempotencyKey') : null);
  }

  @override
  Future<void> setAvailable(String id, bool available) async {
    await _lag(250);
    _b.properties[id] = _get(id).copyWith(status: available ? ListingStatus.approved : ListingStatus.unavailable);
  }

  @override
  Future<List<BoostPackage>> boostPackages() async {
    await _lag(200);
    return const [
      BoostPackage(id: 'b7', days: 7, price: 300, description: 'Top priority in search for 7 days'),
      BoostPackage(id: 'b15', days: 15, price: 550, description: 'Top priority in search for 15 days'),
      BoostPackage(id: 'b30', days: 30, price: 1000, description: 'Top priority for 30 days and shown in suggestions'),
    ];
  }

  @override
  Future<List<TenantCandidate>> tenantCandidates(String propertyId) async {
    await _lag(200);
    return const [TenantCandidate(id: 'u_usman', name: 'Usman Tariq'), TenantCandidate(id: 'u_hamza', name: 'Hamza Ali')];
  }

  @override
  Future<void> markRented({required String propertyId, required String tenantId, required int rent, required int dueDay, required DateTime start}) async {
    await _lag();
    final p = _get(propertyId);
    _b.properties[propertyId] = p.copyWith(status: ListingStatus.rented);
    final id = 'rt_${_b.newId()}';
    _b.rentals[id] = Rental(
      id: id, propertyId: propertyId, propertyTitle: p.title, propertyPhoto: p.photos.isEmpty ? '' : p.photos.first, role: RentRole.landlord,
      otherPartyName: tenantId == 'u_hamza' ? 'Hamza Ali' : 'Usman Tariq', monthlyRent: rent, dueDay: dueDay, since: start,
      months: [for (var i = 0; i < 12; i++) RentMonth(month: DateTime(start.year, start.month + i), status: i == 0 ? PaymentStatus.due : PaymentStatus.upcoming)],
    );
  }
}

class MockPaymentRepository implements PaymentRepository {
  @override
  Future<PaymentResult> start({required PaymentPurpose purpose, String? refId, String? packageId, required PaymentChannel channel, required String idempotencyKey}) async {
    await _lag(800);
    return PaymentResult(paymentId: 'pay_$idempotencyKey');
  }

  @override
  Future<bool> isPaid(String paymentId) async => true;
}

class MockRequirementRepository implements RequirementRepository {
  MockRequirementRepository(this._b);
  final MockBackend _b;
  @override
  Future<List<Requirement>> list() async {
    await _lag();
    return _b.requirements.values.toList();
  }

  @override
  Future<Requirement> save(Requirement r, {String? id}) async {
    await _lag();
    final key = id ?? 'r_${_b.newId()}';
    final saved = Requirement(
      id: key, type: r.type, locations: r.locations, sizeMin: r.sizeMin, sizeMax: r.sizeMax, unit: r.unit, portions: r.portions,
      bedrooms: r.bedrooms, bathrooms: r.bathrooms, budgetMin: r.budgetMin, budgetMax: r.budgetMax, preferences: r.preferences, active: r.active,
    );
    _b.requirements[key] = saved;
    return saved;
  }

  @override
  Future<void> setActive(String id, bool active) async {
    await _lag(200);
    final r = _b.requirements[id] ?? (throw ApiException('Not found', statusCode: 404));
    _b.requirements[id] = r.copyWith(active: active);
  }

  @override
  Future<void> delete(String id) async {
    await _lag(200);
    _b.requirements.remove(id);
  }
}

class MockVisitRepository implements VisitRepository {
  MockVisitRepository(this._b);
  final MockBackend _b;
  final _mine = <String, VisitRequest>{};

  VisitRequest _v(String id) => _b.visits[id] ?? (throw ApiException('Not found', statusCode: 404));

  @override
  Future<void> request({required String propertyId, required DateTime date, required TimeSlot slot, required String note}) async {
    await _lag();
    final p = _b.properties[propertyId] ?? (throw ApiException('Not found', statusCode: 404));
    if (_mine[propertyId]?.status == VisitStatus.requested) throw ApiException('You already requested a visit for this property.', statusCode: 409);
    _mine[propertyId] = VisitRequest(id: _b.newId(), propertyId: propertyId, propertyTitle: p.title, requesterName: _b.me.name, preferredDate: date, slot: slot, note: note);
  }

  @override
  Future<VisitRequest?> myRequest(String propertyId) async {
    await _lag(150);
    return _mine[propertyId];
  }

  @override
  Future<List<VisitRequest>> forProperty(String propertyId) async {
    await _lag();
    return _b.visits.values.where((v) => v.propertyId == propertyId).toList();
  }

  @override
  Future<void> schedule(String id, DateTime at) async {
    await _lag();
    if (at.isBefore(DateTime.now())) throw ApiException('Pick a time in the future.', statusCode: 400);
    _b.visits[id] = _v(id).copyWith(status: VisitStatus.scheduled, scheduledAt: at);
  }

  @override
  Future<void> decline(String id) async {
    await _lag();
    _b.visits[id] = _v(id).copyWith(status: VisitStatus.declined);
  }

  @override
  Future<void> cancel(String id) async {
    await _lag();
    _b.visits[id] = _v(id).copyWith(status: VisitStatus.cancelled);
  }
}

class MockRentRepository implements RentRepository {
  MockRentRepository(this._b);
  final MockBackend _b;

  Rental _r(String id) => _b.rentals[id] ?? (throw ApiException('Not found', statusCode: 404));

  Rental _update(String id, DateTime month, PaymentStatus from, RentRole role, RentMonth Function(RentMonth) change) {
    final r = _r(id);
    if (r.role != role) throw ApiException('You are not allowed to do this.', statusCode: 403);
    final months = [
      for (final m in r.months)
        if (m.month.year == month.year && m.month.month == month.month)
          (m.status == from ? change(m) : throw ApiException('This month was already updated.', statusCode: 409))
        else
          m,
    ];
    return _b.rentals[id] = Rental(id: r.id, propertyId: r.propertyId, propertyTitle: r.propertyTitle, propertyPhoto: r.propertyPhoto, role: r.role, otherPartyName: r.otherPartyName, monthlyRent: r.monthlyRent, dueDay: r.dueDay, months: months, since: r.since);
  }

  @override
  Future<List<Rental>> rentals() async {
    await _lag();
    return _b.rentals.values.toList();
  }

  @override
  Future<Rental> get(String id) async {
    await _lag(250);
    return _r(id);
  }

  @override
  Future<Rental> payOnline(String rentalId, DateTime month, XFile receipt) async {
    await _lag(700);
    return _update(rentalId, month, PaymentStatus.due, RentRole.tenant,
        (m) => RentMonth(month: m.month, status: PaymentStatus.paid, method: PayMethod.online, paidOn: DateTime.now(), receiptUrl: receipt.path),);
  }

  @override
  Future<Rental> payCash(String rentalId, DateTime month) async {
    await _lag();
    return _update(rentalId, month, PaymentStatus.due, RentRole.tenant, (m) => RentMonth(month: m.month, status: PaymentStatus.awaiting, method: PayMethod.cash, paidOn: DateTime.now()));
  }

  @override
  Future<Rental> confirm(String rentalId, DateTime month) async {
    await _lag();
    return _update(rentalId, month, PaymentStatus.awaiting, RentRole.landlord, (m) => RentMonth(month: m.month, status: PaymentStatus.paid, method: m.method, paidOn: m.paidOn));
  }

  @override
  Future<Rental> reject(String rentalId, DateTime month) async {
    await _lag();
    return _update(rentalId, month, PaymentStatus.awaiting, RentRole.landlord, (m) => RentMonth(month: m.month, status: PaymentStatus.due));
  }

  @override
  Future<void> remind(String rentalId) async {
    await _lag(300);
    _r(rentalId);
  }
}

class MockChatRepository implements ChatRepository {
  MockChatRepository(this._b);
  final MockBackend _b;

  @override
  Future<List<ChatThread>> threads() async {
    await _lag();
    return _b.threads.values.toList()..sort((a, b) => b.updatedAt.compareTo(a.updatedAt));
  }

  @override
  Future<ChatThread> thread(String id) async {
    await _lag(150);
    return _b.threads[id] ?? (throw ApiException('Not found', statusCode: 404));
  }

  @override
  Future<List<ChatMessage>> messages(String threadId) async {
    await _lag(200);
    return List.of(_b.messages[threadId] ?? const []);
  }

  @override
  Future<ChatMessage> send(String threadId, String text) async {
    await _lag(300);
    final t = _b.threads[threadId] ?? (throw ApiException('Not found', statusCode: 404));
    final m = ChatMessage(id: _b.newId(), text: text, mine: true, sentAt: DateTime.now());
    _b.messages.putIfAbsent(threadId, () => []).add(m);
    _b.threads[threadId] = ChatThread(id: t.id, otherName: t.otherName, otherRole: t.otherRole, propertyId: t.propertyId, propertyTitle: t.propertyTitle, propertyPhoto: t.propertyPhoto, propertyRent: t.propertyRent, lastMessage: text, updatedAt: m.sentAt);
    return m;
  }

  @override
  Future<String> openThread(String propertyId) async {
    await _lag(250);
    for (final t in _b.threads.values) {
      if (t.propertyId == propertyId) return t.id;
    }
    final p = _b.properties[propertyId] ?? (throw ApiException('Not found', statusCode: 404));
    final id = 'c_${_b.newId()}';
    _b.threads[id] = ChatThread(id: id, otherName: p.ownerName, otherRole: 'Landlord', propertyId: p.id, propertyTitle: p.title, propertyPhoto: p.photos.isEmpty ? '' : p.photos.first, propertyRent: p.rent, lastMessage: '', updatedAt: DateTime.now());
    return id;
  }
}

class MockNotificationRepository implements NotificationRepository {
  MockNotificationRepository(this._b);
  final MockBackend _b;
  @override
  Future<List<AppNotification>> list() async {
    await _lag();
    return List.of(_b.notifications);
  }

  @override
  Future<void> markRead(String id) async {
    final i = _b.notifications.indexWhere((n) => n.id == id);
    if (i >= 0) {
      final n = _b.notifications[i];
      _b.notifications[i] = AppNotification(id: n.id, kind: n.kind, title: n.title, body: n.body, targetId: n.targetId, createdAt: n.createdAt, read: true);
    }
  }
}

class MockReportRepository implements ReportRepository {
  @override
  Future<void> submit({required ReportReason reason, required String details, String? propertyId}) => _lag(500);
}
