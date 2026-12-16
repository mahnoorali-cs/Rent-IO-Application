import 'dart:io';

import 'package:flutter/material.dart';
import 'package:video_player/video_player.dart';

import '../../app/theme.dart';

/// Loads a photo from a bundled asset (`asset:`), an HTTPS URL or a local
/// file picked on this device. Plain http:// images are refused.
class AppImage extends StatelessWidget {
  const AppImage(this.src, {super.key, this.width, this.height, this.radius = 0, this.fit = BoxFit.cover});
  final String src;
  final double? width, height;
  final double radius;
  final BoxFit fit;

  @override
  Widget build(BuildContext context) {
    Widget fallback() => Container(width: width, height: height, color: AppColors.line, child: const Icon(Icons.image_outlined, color: AppColors.muted));
    late final Widget img;
    if (src.startsWith('asset:')) {
      img = Image.asset(src.substring(6), width: width, height: height, fit: fit, errorBuilder: (_, __, ___) => fallback());
    } else if (src.startsWith('https://')) {
      img = Image.network(
        src,
        width: width,
        height: height,
        fit: fit,
        cacheWidth: width == null ? null : (width! * MediaQuery.devicePixelRatioOf(context)).round(),
        errorBuilder: (_, __, ___) => fallback(),
        loadingBuilder: (c, child, p) => p == null ? child : Container(width: width, height: height, color: AppColors.line),
      );
    } else if (src.isNotEmpty && !src.contains('://')) {
      img = Image.file(File(src), width: width, height: height, fit: fit, errorBuilder: (_, __, ___) => fallback());
    } else {
      img = fallback();
    }
    return radius == 0 ? img : ClipRRect(borderRadius: BorderRadius.circular(radius), child: img);
  }
}

/// Inline video player with play/pause; disposes its controller.
class AppVideo extends StatefulWidget {
  const AppVideo(this.src, {super.key, this.height = 200});
  final String src;
  final double height;
  @override
  State<AppVideo> createState() => _AppVideoState();
}

class _AppVideoState extends State<AppVideo> {
  VideoPlayerController? _c;
  bool _failed = false;

  @override
  void initState() {
    super.initState();
    final s = widget.src;
    final VideoPlayerController? c = s.startsWith('asset:')
        ? VideoPlayerController.asset(s.substring(6))
        : s.startsWith('https://')
            ? VideoPlayerController.networkUrl(Uri.parse(s))
            : (s.isNotEmpty && !s.contains('://') ? VideoPlayerController.file(File(s)) : null);
    if (c == null) {
      _failed = true;
      return;
    }
    _c = c;
    c.initialize().then((_) {
      if (mounted) setState(() {});
    }).catchError((Object _) {
      if (mounted) setState(() => _failed = true);
    });
    c.addListener(() {
      if (mounted) setState(() {});
    });
  }

  @override
  void dispose() {
    _c?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = _c;
    return Container(
      height: widget.height,
      decoration: BoxDecoration(color: AppColors.ink, borderRadius: AppRadius.button, border: Border.all(color: AppColors.ink, width: 2)),
      clipBehavior: Clip.antiAlias,
      child: _failed || c == null
          ? const Center(child: Text('Video unavailable', style: TextStyle(color: Colors.white)))
          : !c.value.isInitialized
              ? const Center(child: CircularProgressIndicator(color: Colors.white))
              : Stack(
                  alignment: Alignment.center,
                  children: [
                    Center(child: AspectRatio(aspectRatio: c.value.aspectRatio, child: VideoPlayer(c))),
                    Material(
                      color: Colors.black38,
                      shape: const CircleBorder(),
                      child: IconButton(
                        tooltip: c.value.isPlaying ? 'Pause' : 'Play',
                        iconSize: 34,
                        color: Colors.white,
                        icon: Icon(c.value.isPlaying ? Icons.pause_rounded : Icons.play_arrow_rounded),
                        onPressed: () => c.value.isPlaying ? c.pause() : c.play(),
                      ),
                    ),
                    Positioned(left: 0, right: 0, bottom: 0, child: VideoProgressIndicator(c, allowScrubbing: true, colors: const VideoProgressColors(playedColor: AppColors.yellow))),
                  ],
                ),
    );
  }
}
