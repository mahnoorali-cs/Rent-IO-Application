import '../core/config/env.dart';
import '../domain/models.dart';
import '../domain/property_draft.dart';

// Converts Django REST JSON into the app's domain models, and the app's
// choices back into API values. Every reader is defensive: a missing or
// unexpected value falls back to a safe default instead of crashing a screen.

// ------------------------------------------------------------ primitives
String str(Object? v, [String d = '']) => v == null ? d : '$v';
String? strOrNull(Object? v) => v == null || '$v'.isEmpty ? null : '$v';
int toInt(Object? v, [int d = 0]) => v is num ? v.toInt() : (num.tryParse('$v')?.toInt() ?? d);
int? intOrNull(Object? v) => v == null ? null : (v is num ? v.toInt() : num.tryParse('$v')?.toInt());
double toDouble(Object? v, [double d = 0]) => v is num ? v.toDouble() : (double.tryParse('$v') ?? d);
double? doubleOrNull(Object? v) => v == null ? null : (v is num ? v.toDouble() : double.tryParse('$v'));
bool toBool(Object? v, [bool d = false]) => v is bool ? v : d;
DateTime toDate(Object? v) => DateTime.tryParse('$v')?.toLocal() ?? DateTime.now();
DateTime? dateOrNull(Object? v) => v == null ? null : DateTime.tryParse('$v')?.toLocal();
Map<String, dynamic> obj(Object? v) => v is Map<dynamic, dynamic> ? v.cast<String, dynamic>() : const {};
List<Map<String, dynamic>> objs(Object? v) {
  final data = v is Map<dynamic, dynamic> ? v['results'] : v;
  return data is List ? data.whereType<Map<dynamic, dynamic>>().map((e) => e.cast<String, dynamic>()).toList() : const [];
}

/// "2026-11" → DateTime(2026, 11).
DateTime monthOf(Object? v) {
  final m = RegExp(r'^(\d{4})-(\d{2})').firstMatch('$v');
  return m == null ? DateTime.now() : DateTime(int.parse(m.group(1)!), int.parse(m.group(2)!));
}

String monthKey(DateTime d) => '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}';
String dateKey(DateTime d) => '${monthKey(d)}-${d.day.toString().padLeft(2, '0')}';

/// Media URLs come back absolute; a relative one is resolved against the API host.
String? mediaUrl(Object? v) {
  final s = strOrNull(v);
  if (s == null) return null;
  final u = Uri.tryParse(s);
  if (u == null) return null;
  return u.hasScheme ? s : Env.apiOrigin.resolveUri(u).toString();
}

// ------------------------------------------------------------ enums ⇄ API
const _typeToApi = {
  PropertyType.house: 'house',
  PropertyType.hostelRoom: 'hostel_room',
  PropertyType.flat: 'flat',
  PropertyType.shop: 'shop',
};
String typeToApi(PropertyType t) => _typeToApi[t]!;
PropertyType typeFromApi(Object? v) =>
    _typeToApi.entries.firstWhere((e) => e.value == v, orElse: () => const MapEntry(PropertyType.house, 'house')).key;

SizeUnit unitFromApi(Object? v) => SizeUnit.values.firstWhere((u) => u.name == v, orElse: () => SizeUnit.marla);

String furnishingToApi(Furnishing f) => f == Furnishing.semi ? 'semi_furnished' : f.name;
Furnishing furnishingFromApi(Object? v) => switch (v) {
      'semi_furnished' => Furnishing.semi,
      'furnished' => Furnishing.furnished,
      _ => Furnishing.unfurnished,
    };

const _portions = {'lower': 'Lower portion', 'middle': 'Middle portion', 'upper': 'Upper portion'};
String? portionLabel(Object? v) => _portions[v];
String portionToApi(String label) =>
    _portions.entries.firstWhere((e) => e.value == label, orElse: () => const MapEntry('lower', '')).key;

const _rooms = {'single': 'Single room', 'shared': 'Shared room'};
String? roomLabel(Object? v) => _rooms[v];
String? roomToApi(String? label) => label == null ? null : _rooms.entries.where((e) => e.value == label).map((e) => e.key).firstOrNull;

/// Shop / market level labels used by the app ⇄ integer floor in the API.
const _levels = {'Basement': -1, 'Ground floor': 0, 'First floor': 1};
String? levelLabel(Object? v) {
  final n = intOrNull(v);
  if (n == null) return null;
  return _levels.entries.where((e) => e.value == n).map((e) => e.key).firstOrNull ?? 'Floor $n';
}

int? levelToApi(String? label) => label == null ? null : _levels[label];

ListingStatus listingStatusFromApi(Object? v) => switch (v) {
      'approved' => ListingStatus.approved,
      'rejected' => ListingStatus.rejected,
      'rented' => ListingStatus.rented,
      'hidden' || 'archived' => ListingStatus.unavailable,
      _ => ListingStatus.pending, // draft, pending_payment, pending_review
    };

String sortToApi(SortOrder s) => switch (s) {
      SortOrder.priceLow => 'price_asc',
      SortOrder.priceHigh => 'price_desc',
      SortOrder.newest => 'newest',
      SortOrder.oldest => 'oldest',
      SortOrder.sizeSmall => 'size_asc',
      SortOrder.sizeLarge => 'size_desc',
    };

String reportReasonToApi(ReportReason r) => switch (r) {
      ReportReason.fake => 'fake_listing',
      ReportReason.wrongDetails => 'wrong_details',
      ReportReason.abuse => 'abusive_user',
      ReportReason.other => 'other',
    };

// ------------------------------------------------------------ users
NotificationPrefs prefsFromApi(Map<String, dynamic> j) => NotificationPrefs(
      matches: toBool(j['new_matches'], true),
      messages: toBool(j['messages'], true),
      visits: toBool(j['visits'], true),
      rent: toBool(j['rent_reminders'], true),
    );

Map<String, dynamic> prefsToApi(NotificationPrefs p) =>
    {'new_matches': p.matches, 'messages': p.messages, 'visits': p.visits, 'rent_reminders': p.rent};

AppUser userFromApi(Map<String, dynamic> j, [NotificationPrefs prefs = const NotificationPrefs()]) => AppUser(
      id: str(j['public_id']),
      name: str(j['full_name']),
      phone: str(j['phone']),
      email: str(j['email']),
      avatarUrl: mediaUrl(j['avatar_url']),
      prefs: prefs,
    );

// ------------------------------------------------------------ properties
MatchInfo _match(Object? v) {
  final m = obj(v);
  final kind = switch (m['type']) { 'exact' => MatchKind.exact, 'partial' => MatchKind.partial, _ => MatchKind.none };
  final reasons = objs(m['mismatches']).map((x) => str(x['label'])).where((s) => s.isNotEmpty);
  return MatchInfo(kind, reasons.join(' · '));
}

/// Card (feed, favourites, my properties) or full detail; detail-only fields
/// are simply absent on cards.
Property propertyFromApi(Map<String, dynamic> j) {
  final type = typeFromApi(j['property_type']);
  final media = objs(j['media']);
  final photos = [
    for (final m in media)
      if (m['media_type'] == 'photo') mediaUrl(m['url']),
  ].whereType<String>().toList();
  final cover = mediaUrl(j['cover_photo_url']);
  final video = media.where((m) => m['media_type'] == 'video').map((m) => mediaUrl(m['url'])).whereType<String>().firstOrNull;
  final landlord = obj(j['landlord']);
  final boost = obj(j['boost']);
  final badges = j['badges'] is List ? (j['badges'] as List).whereType<String>().toSet() : const <String>{};
  final position = j['portion_position'];
  final floor = j['floor_level'];

  // Cards only say "boosted"; my-properties gives the end date.
  DateTime? boostedUntil = dateOrNull(boost['ends_at']);
  if (boostedUntil == null && badges.contains('boosted')) boostedUntil = DateTime.now().add(const Duration(days: 1));

  return Property(
    id: str(j['public_id']),
    ownerId: str(landlord['public_id']),
    ownerName: str(landlord['full_name']),
    type: type,
    title: str(j['title'], type.label),
    rent: toInt(j['monthly_rent']),
    sizeValue: toDouble(j['size_value']),
    sizeUnit: unitFromApi(j['size_unit']),
    city: str(j['city']),
    area: str(j['area']),
    // "Society / address" in the app: a known society, else the typed address.
    society: str(j['society'] ?? j['address_line']),
    description: str(j['description']),
    bedrooms: intOrNull(j['bedrooms']),
    bathrooms: intOrNull(j['bathrooms']),
    portions: intOrNull(j['total_portions']),
    storeys: intOrNull(j['total_storeys']),
    rentMode: j['rent_scope'] == 'portion' || position != null ? RentMode.portion : RentMode.whole,
    portionLabel: portionLabel(position),
    roomType: roomLabel(j['room_type']),
    floorLevel: type == PropertyType.shop ? levelLabel(floor) : null,
    floorNumber: type == PropertyType.flat ? intOrNull(floor) : null,
    furnishing: furnishingFromApi(j['furnishing']),
    parking: toBool(j['has_parking']),
    photos: photos.isNotEmpty ? photos : [if (cover != null) cover],
    videoUrl: video,
    status: listingStatusFromApi(j['status']),
    rejectReason: strOrNull(j['rejection_reason']),
    boostedUntil: boostedUntil,
    match: _match(j['match']),
    isFavourite: toBool(j['is_favourite']),
    showPhone: toBool(landlord['phone_visible'], true),
    visitRequests: toInt(j['open_visit_requests']),
    createdAt: toDate(j['approved_at'] ?? j['created_at'] ?? j['saved_at']),
  );
}

/// Query string for GET /properties/ from the Home search and Filters sheet.
Map<String, dynamic> searchQuery(SearchFilters f, int page) => {
      'page': page,
      'page_size': 20,
      'category': f.category.name,
      if (f.type != null) 'type': typeToApi(f.type!),
      if (f.query.trim().isNotEmpty) 'q': f.query.trim(),
      if (f.city.trim().isNotEmpty) 'city_name': f.city.trim(),
      if (f.area.trim().isNotEmpty) 'area_name': f.area.trim(),
      if (f.society.trim().isNotEmpty) 'society_name': f.society.trim(),
      if (f.sizeMin != null || f.sizeMax != null) 'size_unit': f.unit.name,
      if (f.sizeMin != null) 'size_min': f.sizeMin,
      if (f.sizeMax != null) 'size_max': f.sizeMax,
      if (f.rentMin != null) 'rent_min': f.rentMin,
      if (f.rentMax != null) 'rent_max': f.rentMax,
      if (f.portions != null) 'portions': f.portions,
      if (f.storeys != null) 'storeys': f.storeys,
      if (roomToApi(f.roomType) != null) 'room_type': roomToApi(f.roomType),
      if (levelToApi(f.floorLevel) != null) 'floor_level': levelToApi(f.floorLevel),
      // The top choice of each picker means "or more" (4+ bedrooms, 3+ baths).
      if (f.bedrooms != null) (f.bedrooms! >= 4 ? 'bedrooms_min' : 'bedrooms'): f.bedrooms,
      if (f.bathrooms != null) (f.bathrooms! >= 3 ? 'bathrooms_min' : 'bathrooms'): f.bathrooms,
      if (f.furnishing != null) 'furnishing': furnishingToApi(f.furnishing!),
      if (f.parking) 'parking': 'required',
      'sort': sortToApi(f.sort),
    };

/// Body for POST /me/properties/ and PATCH /me/properties/{id}/. Every
/// type-specific field is sent (null when it doesn't apply), so switching
/// the type of a draft clears the old type's fields. [areaId]/[societyId]
/// come from the location lookup; text that isn't a known society is kept
/// as the address line.
Map<String, dynamic> draftToApi(PropertyDraft d, {required int areaId, int? societyId, required bool includeType}) {
  final house = d.type == PropertyType.house;
  final portion = house && d.rentMode == RentMode.portion;
  final hostel = d.type == PropertyType.hostelRoom;
  final residential = d.type == PropertyType.house || d.type == PropertyType.flat;
  return {
    if (includeType) 'property_type': typeToApi(d.type),
    'rent_scope': house ? d.rentMode.name : null,
    'total_portions': house ? d.portionsInHouse : null,
    'total_storeys': house ? d.storeys : null,
    'portion_position': portion ? portionToApi(d.portionLabel) : null,
    'room_type': hostel ? roomToApi(d.roomType) : null,
    'floor_level': switch (d.type) {
      PropertyType.shop => levelToApi(d.floorLevel) ?? 0,
      PropertyType.flat => int.tryParse(d.floorNumber),
      _ => null,
    },
    'area_id': areaId,
    'society_id': societyId,
    'address_line': societyId == null ? d.society.trim() : '',
    'size_value': (double.tryParse(d.sizeValue.trim()) ?? 0).toString(),
    'size_unit': d.unit.name,
    'bedrooms': residential ? int.tryParse(d.bedrooms) : null,
    'bathrooms': int.tryParse(d.bathrooms),
    'furnishing': d.type == PropertyType.shop ? null : furnishingToApi(d.furnishing),
    'has_parking': d.parking,
    'description': d.description.trim(),
    'monthly_rent': (int.tryParse(d.rent.replaceAll(',', '').trim()) ?? 0).toString(),
    'show_phone': d.showPhone,
  };
}

// ------------------------------------------------------------ billing
BoostPackage boostFromApi(Map<String, dynamic> j) {
  final days = toInt(j['duration_days']);
  return BoostPackage(
    id: str(j['code']),
    days: days,
    price: toInt(j['price']),
    description: toBool(j['shown_in_suggestions'])
        ? 'Top priority for $days days and shown in suggestions'
        : 'Top priority in search for $days days',
  );
}

ListingQuote quoteFromApi(Map<String, dynamic> j) {
  final free = toBool(j['free_listing_available']);
  return ListingQuote(fee: free ? 0 : toInt(j['amount']), freeUsed: !free);
}

// ------------------------------------------------------------ requirements
Requirement requirementFromApi(Map<String, dynamic> j) => Requirement(
      id: str(j['id']),
      type: typeFromApi(j['property_type']),
      locations: objs(j['areas']).map((a) => str(a['name'])).where((s) => s.isNotEmpty).toList(),
      sizeMin: doubleOrNull(j['size_min']),
      sizeMax: doubleOrNull(j['size_max']),
      unit: unitFromApi(j['size_unit']),
      portions: intOrNull(j['portions']),
      bedrooms: intOrNull(j['bedrooms']),
      bathrooms: intOrNull(j['bathrooms']),
      budgetMin: toInt(j['budget_min']),
      budgetMax: toInt(j['budget_max']),
      preferences: str(j['other_preferences']),
      active: j['status'] != 'paused',
      exactMatches: toInt(obj(j['match_counts'])['exact']),
      partialMatches: toInt(obj(j['match_counts'])['partial']),
    );

Map<String, dynamic> requirementToApi(Requirement r, List<int> areaIds) => {
      'property_type': typeToApi(r.type),
      'area_ids': areaIds,
      'size_min': r.sizeMin,
      'size_max': r.sizeMax,
      'size_unit': (r.sizeMin != null || r.sizeMax != null) ? r.unit.name : null,
      'portions': r.type == PropertyType.house ? r.portions : null,
      'bedrooms': r.bedrooms,
      'bathrooms': r.bathrooms,
      'budget_min': r.budgetMin,
      'budget_max': r.budgetMax,
      'other_preferences': r.preferences.trim(),
      'status': r.active ? 'active' : 'paused',
    };

// ------------------------------------------------------------ visits
VisitRequest visitFromApi(Map<String, dynamic> j) {
  final p = obj(j['property']);
  return VisitRequest(
    id: str(j['id']),
    propertyId: str(p['public_id']),
    propertyTitle: str(p['title']),
    requesterName: str(obj(j['requester'])['full_name']),
    preferredDate: toDate(j['preferred_date']),
    slot: TimeSlot.values.firstWhere((s) => s.name == j['preferred_slot'], orElse: () => TimeSlot.morning),
    note: str(j['note']),
    status: switch (j['status']) {
      'scheduled' || 'completed' => VisitStatus.scheduled,
      'declined' => VisitStatus.declined,
      'cancelled' => VisitStatus.cancelled,
      _ => VisitStatus.requested,
    },
    scheduledAt: dateOrNull(j['scheduled_at']),
  );
}

TenantCandidate candidateFromApi(Map<String, dynamic> j) =>
    // The id is the visit request: that is what "Mark as rented" sends back.
    TenantCandidate(id: str(j['visit_request_id']), name: str(obj(j['user'])['full_name']));

// ------------------------------------------------------------ rent
PaymentStatus _installmentStatus(Object? v) => switch (v) {
      'due' => PaymentStatus.due,
      'awaiting_confirmation' => PaymentStatus.awaiting,
      'paid' => PaymentStatus.paid,
      _ => PaymentStatus.upcoming,
    };

/// GET /tenancies/{id}/ → Rental. Method and paid date come from the
/// payment history, matched by month.
Rental rentalFromApi(Map<String, dynamic> j) {
  final byMonth = <String, Map<String, dynamic>>{};
  for (final h in objs(j['history'])) {
    byMonth.putIfAbsent(str(h['month']), () => h); // history is newest first
  }
  final current = obj(j['current']);
  final pending = obj(current['pending_payment']);
  if (pending.isNotEmpty) byMonth[str(current['month'])] = pending;

  final property = obj(j['property']);
  return Rental(
    id: str(j['id']),
    propertyId: str(property['public_id']),
    propertyTitle: str(property['title']),
    propertyPhoto: mediaUrl(property['cover_photo_url']) ?? '',
    role: j['my_role'] == 'landlord' ? RentRole.landlord : RentRole.tenant,
    otherPartyName: str(obj(j['other_party'])['full_name']),
    monthlyRent: toInt(j['monthly_rent']),
    dueDay: toInt(j['due_day'], 1),
    since: monthOf(j['start_month']),
    months: [
      for (final m in objs(j['months']))
        () {
          final pay = byMonth[str(m['month'])] ?? const <String, dynamic>{};
          final status = _installmentStatus(m['status']);
          final hasPay = status == PaymentStatus.paid || status == PaymentStatus.awaiting;
          return RentMonth(
            month: monthOf(m['month']),
            status: status,
            method: !hasPay ? null : (pay['method'] == 'cash' ? PayMethod.cash : (pay['method'] == null ? null : PayMethod.online)),
            paidOn: hasPay ? dateOrNull(pay['paid_on']) : null,
            receiptUrl: hasPay ? mediaUrl(pay['receipt_url']) : null,
          );
        }(),
    ],
  );
}

/// Installment id for a month of a tenancy, from the raw detail JSON.
int? installmentFor(Map<String, dynamic> tenancy, DateTime month) {
  final key = monthKey(month);
  for (final m in objs(tenancy['months'])) {
    if (m['month'] == key) return intOrNull(m['installment_id']);
  }
  return null;
}

/// Pending rent payment (cash waiting for the landlord) for a month.
int? pendingPaymentFor(Map<String, dynamic> tenancy, DateTime month) {
  final key = monthKey(month);
  final current = obj(tenancy['current']);
  final pending = obj(current['pending_payment']);
  if (current['month'] == key && pending.isNotEmpty) return intOrNull(pending['id']);
  for (final h in objs(tenancy['history'])) {
    if (h['month'] == key && h['status'] == 'pending') return intOrNull(h['id']);
  }
  return null;
}

// ------------------------------------------------------------ chat
ChatThread threadFromApi(Map<String, dynamic> j) {
  final other = obj(j['other_party']);
  final p = obj(j['property']);
  final last = obj(j['last_message']);
  return ChatThread(
    id: str(j['id']),
    otherName: str(other['full_name']),
    otherRole: other['role'] == 'landlord' ? 'Landlord' : 'Tenant',
    propertyId: str(p['public_id']),
    propertyTitle: str(p['title']),
    propertyPhoto: mediaUrl(p['cover_photo_url']) ?? '',
    propertyRent: toInt(p['monthly_rent']),
    lastMessage: str(last['body']),
    updatedAt: toDate(last['created_at'] ?? j['last_message_at'] ?? j['created_at']),
    unread: toInt(j['unread_count']),
  );
}

ChatMessage messageFromApi(Map<String, dynamic> j) => ChatMessage(
      id: str(j['id']),
      text: str(j['body']),
      mine: toBool(j['is_mine']),
      sentAt: toDate(j['created_at']),
    );

// ------------------------------------------------------------ notifications
AppNotification notificationFromApi(Map<String, dynamic> j) {
  final type = str(j['type']);
  final t = obj(j['target']);
  final (NotificationKind kind, Object? target) = switch (type) {
    'new_match' => (NotificationKind.match, t['property_id']),
    'listing_approved' || 'listing_rejected' || 'boost_expiring' => (NotificationKind.listing, t['property_id']),
    'visit_request' => (NotificationKind.visit, t['property_id']),
    'tenancy_started' || 'cash_payment_to_confirm' || 'payment_confirmed' || 'payment_rejected' || 'rent_due' || 'rent_reminder' =>
      (NotificationKind.payment, t['tenancy_id']),
    'new_message' => (NotificationKind.message, t['conversation_id']),
    // Visit scheduled/declined/cancelled are for the visitor: open the listing.
    _ when type.startsWith('visit_') => (NotificationKind.match, t['property_id']),
    _ => (NotificationKind.other, null),
  };
  return AppNotification(
    id: str(j['id']),
    kind: kind,
    title: str(j['title']),
    body: str(j['body']),
    targetId: strOrNull(target),
    createdAt: toDate(j['created_at']),
    read: toBool(j['is_read']),
  );
}
