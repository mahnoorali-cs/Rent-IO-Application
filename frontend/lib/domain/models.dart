// Immutable domain models shared by all features. fromJson is defensive:
// unknown enum values fall back to a safe default instead of crashing.

T _enum<T extends Enum>(List<T> values, Object? raw, T fallback) {
  for (final v in values) {
    if (v.name == raw) return v;
  }
  return fallback;
}

String _s(Object? v, [String d = '']) => v is String ? v : d;
int _i(Object? v, [int d = 0]) => v is int ? v : (v is num ? v.toInt() : int.tryParse('$v') ?? d);
double _d(Object? v, [double d = 0]) => v is num ? v.toDouble() : double.tryParse('$v') ?? d;
DateTime _dt(Object? v) => DateTime.tryParse('$v')?.toLocal() ?? DateTime.now();
List<String> _ls(Object? v) => v is List ? v.whereType<String>().toList() : const [];

// ---------------------------------------------------------------- users
class AppUser {
  const AppUser({required this.id, required this.name, required this.phone, required this.email, this.avatarUrl, this.prefs = const NotificationPrefs()});
  final String id;
  final String name;
  final String phone;
  final String email;
  final String? avatarUrl;
  final NotificationPrefs prefs;

  String get initials => name.trim().split(RegExp(r'\s+')).take(2).map((w) => w.isEmpty ? '' : w[0].toUpperCase()).join();

  AppUser copyWith({String? name, String? phone, String? email, String? avatarUrl, NotificationPrefs? prefs}) => AppUser(
        id: id,
        name: name ?? this.name,
        phone: phone ?? this.phone,
        email: email ?? this.email,
        avatarUrl: avatarUrl ?? this.avatarUrl,
        prefs: prefs ?? this.prefs,
      );

  factory AppUser.fromJson(Map<String, dynamic> j) => AppUser(
        id: _s(j['id']),
        name: _s(j['name']),
        phone: _s(j['phone']),
        email: _s(j['email']),
        avatarUrl: j['avatar_url'] as String?,
        prefs: NotificationPrefs.fromJson((j['notification_prefs'] as Map?)?.cast<String, dynamic>() ?? const {}),
      );
}

class NotificationPrefs {
  const NotificationPrefs({this.matches = true, this.messages = true, this.visits = true, this.rent = true});
  final bool matches, messages, visits, rent;
  NotificationPrefs copyWith({bool? matches, bool? messages, bool? visits, bool? rent}) => NotificationPrefs(
        matches: matches ?? this.matches,
        messages: messages ?? this.messages,
        visits: visits ?? this.visits,
        rent: rent ?? this.rent,
      );
  Map<String, dynamic> toJson() => {'matches': matches, 'messages': messages, 'visits': visits, 'rent': rent};
  factory NotificationPrefs.fromJson(Map<String, dynamic> j) => NotificationPrefs(
        matches: j['matches'] != false,
        messages: j['messages'] != false,
        visits: j['visits'] != false,
        rent: j['rent'] != false,
      );
}

// ------------------------------------------------------------ properties
enum Category { residential, commercial }

enum PropertyType {
  house('House'),
  hostelRoom('Hostel room'),
  flat('Flat'),
  shop('Shop');

  const PropertyType(this.label);
  final String label;
  Category get category => this == shop ? Category.commercial : Category.residential;
  static List<PropertyType> of(Category c) => values.where((t) => t.category == c).toList();
}

enum SizeUnit {
  marla('Marla', 225),
  kanal('Kanal', 4500),
  sqft('Sq ft', 1),
  sqyd('Sq yd', 9),
  sqm('Sq m', 10.7639);

  const SizeUnit(this.label, this.toSqft);
  final String label;
  final double toSqft;
}

enum ListingStatus {
  pending('Pending'),
  approved('Approved'),
  rejected('Rejected'),
  rented('Rented'),
  unavailable('Unavailable');

  const ListingStatus(this.label);
  final String label;
}

enum MatchKind { exact, partial, none }

enum Furnishing { unfurnished, semi, furnished }

enum RentMode { whole, portion }

class MatchInfo {
  const MatchInfo(this.kind, [this.reason = '']);
  final MatchKind kind;
  final String reason;
}

class Property {
  const Property({
    required this.id,
    required this.ownerId,
    required this.ownerName,
    required this.type,
    required this.title,
    required this.rent,
    required this.sizeValue,
    required this.sizeUnit,
    required this.city,
    required this.area,
    this.society = '',
    this.description = '',
    this.bedrooms,
    this.bathrooms,
    this.portions,
    this.storeys,
    this.rentMode = RentMode.whole,
    this.portionLabel,
    this.roomType,
    this.floorLevel,
    this.floorNumber,
    this.furnishing = Furnishing.unfurnished,
    this.parking = false,
    this.photos = const [],
    this.videoUrl,
    this.status = ListingStatus.pending,
    this.rejectReason,
    this.boostedUntil,
    this.match = const MatchInfo(MatchKind.none),
    this.isFavourite = false,
    this.showPhone = true,
    this.visitRequests = 0,
    required this.createdAt,
  });

  final String id, ownerId, ownerName, title, city, area, society, description;
  final PropertyType type;
  final int rent;
  final double sizeValue;
  final SizeUnit sizeUnit;
  final int? bedrooms, bathrooms, portions, storeys, floorNumber;
  final RentMode rentMode;
  final String? portionLabel, roomType, floorLevel, videoUrl, rejectReason;
  final Furnishing furnishing;
  final bool parking, isFavourite, showPhone;
  final List<String> photos;
  final ListingStatus status;
  final DateTime? boostedUntil;
  final MatchInfo match;
  final int visitRequests;
  final DateTime createdAt;

  Category get category => type.category;
  double get sizeSqft => sizeValue * sizeUnit.toSqft;
  bool get isBoosted => boostedUntil != null && boostedUntil!.isAfter(DateTime.now());
  String get location => [if (society.isNotEmpty) society, area, city].join(', ');
  String get sizeLabel => '${sizeValue % 1 == 0 ? sizeValue.toInt() : sizeValue} ${sizeUnit.label.toLowerCase()}';

  Property copyWith({bool? isFavourite, ListingStatus? status, DateTime? boostedUntil}) => Property(
        id: id, ownerId: ownerId, ownerName: ownerName, type: type, title: title, rent: rent, sizeValue: sizeValue,
        sizeUnit: sizeUnit, city: city, area: area, society: society, description: description, bedrooms: bedrooms,
        bathrooms: bathrooms, portions: portions, storeys: storeys, rentMode: rentMode, portionLabel: portionLabel,
        roomType: roomType, floorLevel: floorLevel, floorNumber: floorNumber, furnishing: furnishing, parking: parking,
        photos: photos, videoUrl: videoUrl, status: status ?? this.status, rejectReason: rejectReason,
        boostedUntil: boostedUntil ?? this.boostedUntil, match: match, isFavourite: isFavourite ?? this.isFavourite,
        showPhone: showPhone, visitRequests: visitRequests, createdAt: createdAt,
      );

  factory Property.fromJson(Map<String, dynamic> j) {
    final m = (j['match'] as Map?)?.cast<String, dynamic>();
    return Property(
      id: _s(j['id']),
      ownerId: _s(j['owner_id']),
      ownerName: _s(j['owner_name']),
      type: _enum(PropertyType.values, j['type'], PropertyType.house),
      title: _s(j['title']),
      rent: _i(j['rent']),
      sizeValue: _d(j['size_value']),
      sizeUnit: _enum(SizeUnit.values, j['size_unit'], SizeUnit.sqft),
      city: _s(j['city']),
      area: _s(j['area']),
      society: _s(j['society']),
      description: _s(j['description']),
      bedrooms: j['bedrooms'] as int?,
      bathrooms: j['bathrooms'] as int?,
      portions: j['portions'] as int?,
      storeys: j['storeys'] as int?,
      rentMode: _enum(RentMode.values, j['rent_mode'], RentMode.whole),
      portionLabel: j['portion_label'] as String?,
      roomType: j['room_type'] as String?,
      floorLevel: j['floor_level'] as String?,
      floorNumber: j['floor_number'] as int?,
      furnishing: _enum(Furnishing.values, j['furnishing'], Furnishing.unfurnished),
      parking: j['parking'] == true,
      photos: _ls(j['photos']),
      videoUrl: j['video_url'] as String?,
      status: _enum(ListingStatus.values, j['status'], ListingStatus.pending),
      rejectReason: j['reject_reason'] as String?,
      boostedUntil: j['boosted_until'] == null ? null : _dt(j['boosted_until']),
      match: m == null ? const MatchInfo(MatchKind.none) : MatchInfo(_enum(MatchKind.values, m['kind'], MatchKind.none), _s(m['reason'])),
      isFavourite: j['is_favourite'] == true,
      showPhone: j['show_phone'] != false,
      visitRequests: _i(j['visit_requests']),
      createdAt: _dt(j['created_at']),
    );
  }
}

enum SortOrder {
  priceLow('Price: Low to High', 'rent'),
  priceHigh('Price: High to Low', '-rent'),
  newest('Recently added', '-created_at'),
  oldest('Oldest first', 'created_at'),
  sizeSmall('Size: Small to Large', 'size_sqft'),
  sizeLarge('Size: Large to Small', '-size_sqft');

  const SortOrder(this.label, this.api);
  final String label;
  final String api;
}

class SearchFilters {
  const SearchFilters({
    this.category = Category.residential,
    this.type,
    this.query = '',
    this.city = 'Lahore',
    this.area = '',
    this.society = '',
    this.sizeMin,
    this.sizeMax,
    this.unit = SizeUnit.marla,
    this.rentMin,
    this.rentMax,
    this.portions,
    this.storeys,
    this.roomType,
    this.floorLevel,
    this.bedrooms,
    this.bathrooms,
    this.furnishing,
    this.parking = false,
    this.sort = SortOrder.newest,
  });

  final Category category;
  final PropertyType? type;
  final String query, city, area, society;
  final double? sizeMin, sizeMax;
  final SizeUnit unit;
  final int? rentMin, rentMax, portions, storeys, bedrooms, bathrooms;
  final String? roomType, floorLevel;
  final Furnishing? furnishing;
  final bool parking;
  final SortOrder sort;

  int get activeCount => [
        area.isNotEmpty, society.isNotEmpty, sizeMin != null, sizeMax != null, rentMin != null, rentMax != null,
        portions != null, storeys != null, roomType != null, floorLevel != null, bedrooms != null, bathrooms != null,
        furnishing != null, parking,
      ].where((b) => b).length;

  SearchFilters copyWith({
    Category? category, PropertyType? Function()? type, String? query, String? city, String? area, String? society,
    double? Function()? sizeMin, double? Function()? sizeMax, SizeUnit? unit, int? Function()? rentMin, int? Function()? rentMax,
    int? Function()? portions, int? Function()? storeys, String? Function()? roomType, String? Function()? floorLevel,
    int? Function()? bedrooms, int? Function()? bathrooms, Furnishing? Function()? furnishing, bool? parking, SortOrder? sort,
  }) =>
      SearchFilters(
        category: category ?? this.category,
        type: type != null ? type() : this.type,
        query: query ?? this.query,
        city: city ?? this.city,
        area: area ?? this.area,
        society: society ?? this.society,
        sizeMin: sizeMin != null ? sizeMin() : this.sizeMin,
        sizeMax: sizeMax != null ? sizeMax() : this.sizeMax,
        unit: unit ?? this.unit,
        rentMin: rentMin != null ? rentMin() : this.rentMin,
        rentMax: rentMax != null ? rentMax() : this.rentMax,
        portions: portions != null ? portions() : this.portions,
        storeys: storeys != null ? storeys() : this.storeys,
        roomType: roomType != null ? roomType() : this.roomType,
        floorLevel: floorLevel != null ? floorLevel() : this.floorLevel,
        bedrooms: bedrooms != null ? bedrooms() : this.bedrooms,
        bathrooms: bathrooms != null ? bathrooms() : this.bathrooms,
        furnishing: furnishing != null ? furnishing() : this.furnishing,
        parking: parking ?? this.parking,
        sort: sort ?? this.sort,
      );

  /// Keeps search state but clears the detailed filters.
  SearchFilters reset() => SearchFilters(category: category, type: type, query: query, city: city, sort: sort);

  Map<String, dynamic> toQuery(int page) => {
        'page': page,
        'category': category.name,
        if (type != null) 'type': type!.name,
        if (query.isNotEmpty) 'q': query,
        'city': city,
        if (area.isNotEmpty) 'area': area,
        if (society.isNotEmpty) 'society': society,
        if (sizeMin != null) 'size_min_sqft': (sizeMin! * unit.toSqft).round(),
        if (sizeMax != null) 'size_max_sqft': (sizeMax! * unit.toSqft).round(),
        if (rentMin != null) 'rent_min': rentMin,
        if (rentMax != null) 'rent_max': rentMax,
        if (portions != null) 'portions': portions,
        if (storeys != null) 'storeys': storeys,
        if (roomType != null) 'room_type': roomType,
        if (floorLevel != null) 'floor_level': floorLevel,
        if (bedrooms != null) 'bedrooms': bedrooms,
        if (bathrooms != null) 'bathrooms': bathrooms,
        if (furnishing != null) 'furnishing': furnishing!.name,
        if (parking) 'parking': true,
        'ordering': sort.api,
      };
}

class Paged<T> {
  const Paged(this.items, {required this.hasMore});
  final List<T> items;
  final bool hasMore;
}

class BoostPackage {
  const BoostPackage({required this.id, required this.days, required this.price, required this.description});
  final String id;
  final int days;
  final int price;
  final String description;
  factory BoostPackage.fromJson(Map<String, dynamic> j) =>
      BoostPackage(id: _s(j['id']), days: _i(j['days']), price: _i(j['price']), description: _s(j['description']));
}

class ListingQuote {
  const ListingQuote({required this.fee, required this.freeUsed});
  final int fee;
  final bool freeUsed;
}

class TenantCandidate {
  const TenantCandidate({required this.id, required this.name});
  final String id, name;
  factory TenantCandidate.fromJson(Map<String, dynamic> j) => TenantCandidate(id: _s(j['id']), name: _s(j['name']));
}

// ---------------------------------------------------------- requirements
class Requirement {
  const Requirement({
    required this.id,
    required this.type,
    required this.locations,
    this.sizeMin,
    this.sizeMax,
    this.unit = SizeUnit.marla,
    this.portions,
    this.bedrooms,
    this.bathrooms,
    required this.budgetMin,
    required this.budgetMax,
    this.preferences = '',
    this.active = true,
    this.exactMatches = 0,
    this.partialMatches = 0,
  });
  final String id;
  final PropertyType type;
  final List<String> locations;
  final double? sizeMin, sizeMax;
  final SizeUnit unit;
  final int? portions, bedrooms, bathrooms;
  final int budgetMin, budgetMax;
  final String preferences;
  final bool active;
  final int exactMatches, partialMatches;

  String get title => '${type.label}, ${locations.isEmpty ? 'Any area' : locations.first}';

  Requirement copyWith({bool? active}) => Requirement(
        id: id, type: type, locations: locations, sizeMin: sizeMin, sizeMax: sizeMax, unit: unit, portions: portions,
        bedrooms: bedrooms, bathrooms: bathrooms, budgetMin: budgetMin, budgetMax: budgetMax, preferences: preferences,
        active: active ?? this.active, exactMatches: exactMatches, partialMatches: partialMatches,
      );

  Map<String, dynamic> toJson() => {
        'type': type.name,
        'locations': locations,
        'size_min': sizeMin,
        'size_max': sizeMax,
        'size_unit': unit.name,
        'portions': portions,
        'bedrooms': bedrooms,
        'bathrooms': bathrooms,
        'budget_min': budgetMin,
        'budget_max': budgetMax,
        'preferences': preferences,
        'active': active,
      };

  factory Requirement.fromJson(Map<String, dynamic> j) => Requirement(
        id: _s(j['id']),
        type: _enum(PropertyType.values, j['type'], PropertyType.house),
        locations: _ls(j['locations']),
        sizeMin: (j['size_min'] as num?)?.toDouble(),
        sizeMax: (j['size_max'] as num?)?.toDouble(),
        unit: _enum(SizeUnit.values, j['size_unit'], SizeUnit.marla),
        portions: j['portions'] as int?,
        bedrooms: j['bedrooms'] as int?,
        bathrooms: j['bathrooms'] as int?,
        budgetMin: _i(j['budget_min']),
        budgetMax: _i(j['budget_max']),
        preferences: _s(j['preferences']),
        active: j['active'] != false,
        exactMatches: _i(j['exact_matches']),
        partialMatches: _i(j['partial_matches']),
      );
}

// ---------------------------------------------------------------- visits
enum VisitStatus { requested, scheduled, declined, cancelled }

enum TimeSlot {
  morning('Morning'),
  afternoon('Afternoon'),
  evening('Evening');

  const TimeSlot(this.label);
  final String label;
}

class VisitRequest {
  const VisitRequest({
    required this.id,
    required this.propertyId,
    required this.propertyTitle,
    required this.requesterName,
    required this.preferredDate,
    required this.slot,
    this.note = '',
    this.status = VisitStatus.requested,
    this.scheduledAt,
  });
  final String id, propertyId, propertyTitle, requesterName, note;
  final DateTime preferredDate;
  final TimeSlot slot;
  final VisitStatus status;
  final DateTime? scheduledAt;

  VisitRequest copyWith({VisitStatus? status, DateTime? scheduledAt}) => VisitRequest(
        id: id, propertyId: propertyId, propertyTitle: propertyTitle, requesterName: requesterName,
        preferredDate: preferredDate, slot: slot, note: note, status: status ?? this.status, scheduledAt: scheduledAt ?? this.scheduledAt,
      );

  factory VisitRequest.fromJson(Map<String, dynamic> j) => VisitRequest(
        id: _s(j['id']),
        propertyId: _s(j['property_id']),
        propertyTitle: _s(j['property_title']),
        requesterName: _s(j['requester_name']),
        preferredDate: _dt(j['preferred_date']),
        slot: _enum(TimeSlot.values, j['slot'], TimeSlot.afternoon),
        note: _s(j['note']),
        status: _enum(VisitStatus.values, j['status'], VisitStatus.requested),
        scheduledAt: j['scheduled_at'] == null ? null : _dt(j['scheduled_at']),
      );
}

// ------------------------------------------------------------------ rent
enum RentRole { landlord, tenant }

enum PaymentStatus {
  upcoming('Upcoming'),
  due('Due'),
  awaiting('Awaiting confirmation'),
  paid('Paid');

  const PaymentStatus(this.label);
  final String label;
}

enum PayMethod {
  online('Online'),
  cash('Cash');

  const PayMethod(this.label);
  final String label;
}

class RentMonth {
  const RentMonth({required this.month, required this.status, this.method, this.paidOn, this.receiptUrl});
  final DateTime month;
  final PaymentStatus status;
  final PayMethod? method;
  final DateTime? paidOn;
  final String? receiptUrl;

  factory RentMonth.fromJson(Map<String, dynamic> j) => RentMonth(
        month: _dt(j['month']),
        status: _enum(PaymentStatus.values, j['status'], PaymentStatus.upcoming),
        method: j['method'] == null ? null : _enum(PayMethod.values, j['method'], PayMethod.online),
        paidOn: j['paid_on'] == null ? null : _dt(j['paid_on']),
        receiptUrl: j['receipt_url'] as String?,
      );
}

class Rental {
  const Rental({
    required this.id,
    required this.propertyId,
    required this.propertyTitle,
    required this.propertyPhoto,
    required this.role,
    required this.otherPartyName,
    required this.monthlyRent,
    required this.dueDay,
    required this.months,
    required this.since,
  });
  final String id, propertyId, propertyTitle, propertyPhoto, otherPartyName;
  final RentRole role;
  final int monthlyRent, dueDay;
  final List<RentMonth> months;
  final DateTime since;

  int get paidCount => months.where((m) => m.status == PaymentStatus.paid).length;
  RentMonth? get current {
    for (final m in months) {
      if (m.status == PaymentStatus.due || m.status == PaymentStatus.awaiting) return m;
    }
    return null;
  }

  factory Rental.fromJson(Map<String, dynamic> j) => Rental(
        id: _s(j['id']),
        propertyId: _s(j['property_id']),
        propertyTitle: _s(j['property_title']),
        propertyPhoto: _s(j['property_photo']),
        role: _enum(RentRole.values, j['role'], RentRole.tenant),
        otherPartyName: _s(j['other_party_name']),
        monthlyRent: _i(j['monthly_rent']),
        dueDay: _i(j['due_day'], 5),
        months: (j['months'] as List? ?? const []).whereType<Map>().map((m) => RentMonth.fromJson(m.cast<String, dynamic>())).toList(),
        since: _dt(j['since']),
      );
}

// ------------------------------------------------------------------ chat
class ChatThread {
  const ChatThread({required this.id, required this.otherName, required this.otherRole, required this.propertyId, required this.propertyTitle, required this.propertyPhoto, required this.propertyRent, required this.lastMessage, required this.updatedAt, this.unread = 0});
  final String id, otherName, otherRole, propertyId, propertyTitle, propertyPhoto, lastMessage;
  final int propertyRent, unread;
  final DateTime updatedAt;
  factory ChatThread.fromJson(Map<String, dynamic> j) => ChatThread(
        id: _s(j['id']),
        otherName: _s(j['other_name']),
        otherRole: _s(j['other_role']),
        propertyId: _s(j['property_id']),
        propertyTitle: _s(j['property_title']),
        propertyPhoto: _s(j['property_photo']),
        propertyRent: _i(j['property_rent']),
        lastMessage: _s(j['last_message']),
        updatedAt: _dt(j['updated_at']),
        unread: _i(j['unread']),
      );
}

class ChatMessage {
  const ChatMessage({required this.id, required this.text, required this.mine, required this.sentAt, this.pending = false});
  final String id, text;
  final bool mine, pending;
  final DateTime sentAt;
  factory ChatMessage.fromJson(Map<String, dynamic> j) =>
      ChatMessage(id: _s(j['id']), text: _s(j['text']), mine: j['mine'] == true, sentAt: _dt(j['sent_at']));
}

// --------------------------------------------------------- notifications
enum NotificationKind { match, visit, listing, payment, message, other }

class AppNotification {
  const AppNotification({required this.id, required this.kind, required this.title, required this.body, required this.createdAt, this.targetId, this.read = false});
  final String id, title, body;
  final NotificationKind kind;
  final String? targetId;
  final DateTime createdAt;
  final bool read;
  factory AppNotification.fromJson(Map<String, dynamic> j) => AppNotification(
        id: _s(j['id']),
        kind: _enum(NotificationKind.values, j['kind'], NotificationKind.other),
        title: _s(j['title']),
        body: _s(j['body']),
        targetId: j['target_id'] as String?,
        createdAt: _dt(j['created_at']),
        read: j['read'] == true,
      );
}

// --------------------------------------------------------------- payments
enum PaymentChannel {
  jazzcash('JazzCash'),
  easypaisa('Easypaisa'),
  card('Debit / credit card');

  const PaymentChannel(this.label);
  final String label;
}

enum ReportReason {
  fake('Fake or misleading listing'),
  wrongDetails('Wrong price or details'),
  abuse('Abusive user'),
  other('Other');

  const ReportReason(this.label);
  final String label;
}
