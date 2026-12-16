import 'package:flutter/material.dart';

import '../../app/theme.dart';

enum ButtonKind { primary, secondary }

/// Solid button with a soft grey shadow and a press animation.
/// While [loading] is true it is disabled, which prevents double submits
/// (double payments, duplicate listings, repeated OTP requests).
class AppButton extends StatefulWidget {
  const AppButton(
    this.label, {
    super.key,
    required this.onPressed,
    this.kind = ButtonKind.primary,
    this.icon,
    this.loading = false,
    this.small = false,
    this.expand = true,
  });

  const AppButton.secondary(
    this.label, {
    super.key,
    required this.onPressed,
    this.icon,
    this.loading = false,
    this.small = false,
    this.expand = true,
  }) : kind = ButtonKind.secondary;

  final String label;
  final VoidCallback? onPressed;
  final ButtonKind kind;
  final IconData? icon;
  final bool loading;
  final bool small;
  final bool expand;

  @override
  State<AppButton> createState() => _AppButtonState();
}

class _AppButtonState extends State<AppButton> {
  bool _down = false;

  @override
  Widget build(BuildContext context) {
    final enabled = widget.onPressed != null && !widget.loading;
    final primary = widget.kind == ButtonKind.primary;
    final bg = primary ? AppColors.yellow : AppColors.grey;
    final child = widget.loading
        ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2.4))
        : Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (widget.icon != null) ...[Icon(widget.icon, size: widget.small ? 16 : 18), const SizedBox(width: 6)],
              Flexible(
                child: Text(
                  widget.label,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontWeight: FontWeight.w700, fontSize: widget.small ? 12 : 13.5, color: AppColors.ink),
                ),
              ),
            ],
          );
    return Semantics(
      button: true,
      enabled: enabled,
      label: widget.label,
      child: AnimatedScale(
        scale: _down ? 0.97 : 1,
        duration: const Duration(milliseconds: 80),
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 120),
          constraints: BoxConstraints(minHeight: widget.small ? 38 : 48, minWidth: widget.expand ? double.infinity : 0),
          decoration: BoxDecoration(
            color: enabled ? bg : bg.withValues(alpha: .55),
            borderRadius: widget.small ? const BorderRadius.all(Radius.circular(10)) : AppRadius.button,
            boxShadow: !enabled ? null : (_down ? AppShadows.pressed : AppShadows.soft),
          ),
          child: Material(
            type: MaterialType.transparency,
            child: InkWell(
              borderRadius: AppRadius.button,
              onTap: enabled ? widget.onPressed : null,
              onTapDown: enabled ? (_) => setState(() => _down = true) : null,
              onTapCancel: () => setState(() => _down = false),
              onTapUp: (_) => setState(() => _down = false),
              child: Padding(
                padding: EdgeInsets.symmetric(horizontal: widget.small ? 12 : 16),
                child: Center(widthFactor: 1, child: child),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Round grey icon button (back, close, notifications, call).
class RoundIconButton extends StatelessWidget {
  const RoundIconButton({super.key, required this.icon, required this.onPressed, required this.tooltip, this.badge = false, this.background});
  final IconData icon;
  final VoidCallback? onPressed;
  final String tooltip;
  final bool badge;
  final Color? background;

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: tooltip,
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          Material(
            color: background ?? AppColors.grey,
            shape: const CircleBorder(),
            elevation: 0,
            shadowColor: Colors.transparent,
            child: InkWell(
              customBorder: const CircleBorder(),
              onTap: onPressed,
              child: Container(
                width: 44,
                height: 44,
                decoration: const BoxDecoration(shape: BoxShape.circle, boxShadow: AppShadows.soft, color: Colors.transparent),
                child: Icon(icon, size: 21, color: AppColors.ink, semanticLabel: tooltip),
              ),
            ),
          ),
          if (badge)
            Positioned(
              right: -1,
              top: -1,
              child: Container(
                width: 12,
                height: 12,
                decoration: BoxDecoration(color: AppColors.red, shape: BoxShape.circle, border: Border.all(color: Colors.white, width: 2)),
              ),
            ),
        ],
      ),
    );
  }
}
