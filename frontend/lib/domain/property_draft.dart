import 'package:image_picker/image_picker.dart';

import 'models.dart';

/// State of the 3-step "Post property" wizard. Photos picked on the device
/// are kept as [XFile]s; photos already on the server (edit mode) as URLs.
class PropertyDraft {
  const PropertyDraft({
    this.editingId,
    this.type = PropertyType.house,
    this.rentMode = RentMode.portion,
    this.portionsInHouse = 2,
    this.storeys = 2,
    this.portionLabel = 'Lower portion',
    this.roomType = 'Single room',
    this.floorLevel = 'Ground floor',
    this.city = 'Lahore',
    this.area = '',
    this.society = '',
    this.sizeValue = '',
    this.unit = SizeUnit.marla,
    this.bedrooms = '',
    this.bathrooms = '',
    this.floorNumber = '',
    this.furnishing = Furnishing.unfurnished,
    this.parking = true,
    this.description = '',
    this.rent = '',
    this.showPhone = true,
    this.newPhotos = const [],
    this.existingPhotos = const [],
    this.video,
    this.existingVideo,
  });

  final String? editingId;
  final PropertyType type;
  final RentMode rentMode;
  final int portionsInHouse, storeys;
  final String portionLabel, roomType, floorLevel;
  final String city, area, society, sizeValue, bedrooms, bathrooms, floorNumber, description, rent;
  final SizeUnit unit;
  final Furnishing furnishing;
  final bool parking, showPhone;
  final List<XFile> newPhotos;
  final List<String> existingPhotos;
  final XFile? video;
  final String? existingVideo;

  Category get category => type.category;
  int get photoCount => newPhotos.length + existingPhotos.length;
  bool get hasVideo => video != null || existingVideo != null;

  PropertyDraft copyWith({
    PropertyType? type, RentMode? rentMode, int? portionsInHouse, int? storeys, String? portionLabel, String? roomType,
    String? floorLevel, String? city, String? area, String? society, String? sizeValue, SizeUnit? unit, String? bedrooms,
    String? bathrooms, String? floorNumber, Furnishing? furnishing, bool? parking, String? description, String? rent,
    bool? showPhone, List<XFile>? newPhotos, List<String>? existingPhotos, XFile? Function()? video, String? Function()? existingVideo,
  }) =>
      PropertyDraft(
        editingId: editingId,
        type: type ?? this.type,
        rentMode: rentMode ?? this.rentMode,
        portionsInHouse: portionsInHouse ?? this.portionsInHouse,
        storeys: storeys ?? this.storeys,
        portionLabel: portionLabel ?? this.portionLabel,
        roomType: roomType ?? this.roomType,
        floorLevel: floorLevel ?? this.floorLevel,
        city: city ?? this.city,
        area: area ?? this.area,
        society: society ?? this.society,
        sizeValue: sizeValue ?? this.sizeValue,
        unit: unit ?? this.unit,
        bedrooms: bedrooms ?? this.bedrooms,
        bathrooms: bathrooms ?? this.bathrooms,
        floorNumber: floorNumber ?? this.floorNumber,
        furnishing: furnishing ?? this.furnishing,
        parking: parking ?? this.parking,
        description: description ?? this.description,
        rent: rent ?? this.rent,
        showPhone: showPhone ?? this.showPhone,
        newPhotos: newPhotos ?? this.newPhotos,
        existingPhotos: existingPhotos ?? this.existingPhotos,
        video: video != null ? video() : this.video,
        existingVideo: existingVideo != null ? existingVideo() : this.existingVideo,
      );

  factory PropertyDraft.fromProperty(Property p) => PropertyDraft(
        editingId: p.id,
        type: p.type,
        rentMode: p.rentMode,
        portionsInHouse: p.portions ?? 1,
        storeys: p.storeys ?? 1,
        portionLabel: p.portionLabel ?? 'Lower portion',
        roomType: p.roomType ?? 'Single room',
        floorLevel: p.floorLevel ?? 'Ground floor',
        city: p.city,
        area: p.area,
        society: p.society,
        sizeValue: p.sizeValue % 1 == 0 ? '${p.sizeValue.toInt()}' : '${p.sizeValue}',
        unit: p.sizeUnit,
        bedrooms: p.bedrooms?.toString() ?? '',
        bathrooms: p.bathrooms?.toString() ?? '',
        floorNumber: p.floorNumber?.toString() ?? '',
        furnishing: p.furnishing,
        parking: p.parking,
        description: p.description,
        rent: '${p.rent}',
        showPhone: p.showPhone,
        existingPhotos: p.photos,
        existingVideo: p.videoUrl,
      );

  /// Fields sent to the API (files go separately as multipart parts).
  Map<String, dynamic> toFields() => {
        'type': type.name,
        'rent_mode': type == PropertyType.house ? rentMode.name : RentMode.whole.name,
        if (type == PropertyType.house) 'portions': portionsInHouse,
        if (type == PropertyType.house) 'storeys': storeys,
        if (type == PropertyType.house && rentMode == RentMode.portion) 'portion_label': portionLabel,
        if (type == PropertyType.hostelRoom) 'room_type': roomType,
        if (type == PropertyType.shop) 'floor_level': floorLevel,
        'city': city.trim(),
        'area': area.trim(),
        'society': society.trim(),
        'size_value': double.tryParse(sizeValue) ?? 0,
        'size_unit': unit.name,
        if (bedrooms.isNotEmpty) 'bedrooms': int.tryParse(bedrooms),
        if (bathrooms.isNotEmpty) 'bathrooms': int.tryParse(bathrooms),
        if (floorNumber.isNotEmpty) 'floor_number': int.tryParse(floorNumber),
        'furnishing': furnishing.name,
        'parking': parking,
        'description': description.trim(),
        'rent': int.tryParse(rent.replaceAll(',', '')) ?? 0,
        'show_phone': showPhone,
        'keep_photos': existingPhotos,
        'keep_video': existingVideo != null && video == null,
      };
}
