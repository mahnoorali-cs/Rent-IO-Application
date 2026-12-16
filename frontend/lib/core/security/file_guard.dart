import 'dart:typed_data';

import 'package:image_picker/image_picker.dart';

class FileRejected implements Exception {
  FileRejected(this.message);
  final String message;
  @override
  String toString() => message;
}

/// Checks uploads before they leave the device: allowed extension, real file
/// type from the first bytes (not just the name), and size limits. The server
/// repeats these checks and re-encodes images, which also strips EXIF/GPS.
class FileGuard {
  FileGuard._();

  static const maxImageBytes = 5 * 1024 * 1024;
  static const maxVideoBytes = 50 * 1024 * 1024;
  static const maxPhotos = 10;

  static Future<XFile> image(XFile f) async {
    final ext = _ext(f.name);
    if (!{'jpg', 'jpeg', 'png', 'webp'}.contains(ext)) throw FileRejected('Use a JPG, PNG or WEBP photo');
    final size = await f.length();
    if (size > maxImageBytes) throw FileRejected('Each photo must be under 5 MB');
    final head = await _head(f);
    final ok = _isJpeg(head) || _isPng(head) || _isWebp(head);
    if (!ok) throw FileRejected('This file is not a valid photo');
    return f;
  }

  static Future<XFile> video(XFile f) async {
    final ext = _ext(f.name);
    if (!{'mp4', 'mov', 'm4v'}.contains(ext)) throw FileRejected('Use an MP4 or MOV video');
    final size = await f.length();
    if (size > maxVideoBytes) throw FileRejected('The video must be under 50 MB');
    final head = await _head(f);
    final isIsoMedia = head.length >= 12 && head[4] == 0x66 && head[5] == 0x74 && head[6] == 0x79 && head[7] == 0x70; // 'ftyp'
    if (!isIsoMedia) throw FileRejected('This file is not a valid video');
    return f;
  }

  static String _ext(String name) {
    final i = name.lastIndexOf('.');
    return i < 0 ? '' : name.substring(i + 1).toLowerCase();
  }

  static Future<Uint8List> _head(XFile f) async {
    final bytes = <int>[];
    await for (final chunk in f.openRead(0, 16)) {
      bytes.addAll(chunk);
    }
    return Uint8List.fromList(bytes);
  }

  static bool _isJpeg(Uint8List b) => b.length > 3 && b[0] == 0xFF && b[1] == 0xD8 && b[2] == 0xFF;
  static bool _isPng(Uint8List b) => b.length > 4 && b[0] == 0x89 && b[1] == 0x50 && b[2] == 0x4E && b[3] == 0x47;
  static bool _isWebp(Uint8List b) =>
      b.length >= 12 && b[0] == 0x52 && b[1] == 0x49 && b[2] == 0x46 && b[3] == 0x46 && b[8] == 0x57 && b[9] == 0x45 && b[10] == 0x42 && b[11] == 0x50;
}
