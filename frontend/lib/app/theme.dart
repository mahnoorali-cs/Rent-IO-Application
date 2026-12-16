import 'package:flutter/material.dart';

class AppColors {
  AppColors._();
  static const yellow = Color(0xFFFFD23F);
  static const yellowDark = Color(0xFFFFC91A);
  static const cream = Color(0xFFFFF6D6);
  static const ink = Color(0xFF111111);
  static const muted = Color(0xFF555555);
  static const grey = Color(0xFFF2F1EC);
  static const line = Color(0xFFEDEDEA);
  static const track = Color(0xFFDAD8D1);
  static const red = Color(0xFFE5484D);
  static const redText = Color(0xFFC92A2A);
  static const tagGreen = Color(0xFFC3F0CA);
  static const tagYellow = Color(0xFFFFE58A);
  static const tagRed = Color(0xFFFFC9C9);
}

class AppShadows {
  AppShadows._();
  static const soft = [
    BoxShadow(color: Color(0x29111111), blurRadius: 8, offset: Offset(0, 3)),
    BoxShadow(color: Color(0x14111111), blurRadius: 2, offset: Offset(0, 1)),
  ];
  static const card = [BoxShadow(color: Color(0x1A111111), blurRadius: 16, offset: Offset(0, 6))];
  static const pressed = [BoxShadow(color: Color(0x24111111), blurRadius: 2, offset: Offset(0, 1))];
}

class AppRadius {
  AppRadius._();
  static const button = BorderRadius.all(Radius.circular(12));
  static const card = BorderRadius.all(Radius.circular(14));
  static const field = BorderRadius.all(Radius.circular(10));
}

ThemeData buildTheme() {
  const text = TextTheme(
    headlineMedium: TextStyle(fontSize: 26, fontWeight: FontWeight.w700, color: AppColors.ink, height: 1.15),
    headlineSmall: TextStyle(fontSize: 22, fontWeight: FontWeight.w700, color: AppColors.ink),
    titleLarge: TextStyle(fontSize: 20, fontWeight: FontWeight.w700, color: AppColors.ink),
    titleMedium: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: AppColors.ink),
    titleSmall: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: AppColors.ink),
    bodyMedium: TextStyle(fontSize: 13, color: AppColors.ink, height: 1.4),
    bodySmall: TextStyle(fontSize: 12, color: AppColors.muted, height: 1.35),
    labelLarge: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: AppColors.ink),
    labelMedium: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: AppColors.ink),
  );
  const fieldBorder = OutlineInputBorder(borderRadius: AppRadius.field, borderSide: BorderSide(color: AppColors.ink, width: 2));
  return ThemeData(
    useMaterial3: true,
    scaffoldBackgroundColor: Colors.white,
    colorScheme: ColorScheme.fromSeed(
      seedColor: AppColors.yellow,
      primary: AppColors.ink,
      secondary: AppColors.yellow,
      surface: Colors.white,
      error: AppColors.redText,
    ),
    textTheme: text,
    appBarTheme: const AppBarTheme(
      backgroundColor: Colors.white,
      surfaceTintColor: Colors.white,
      elevation: 0,
      centerTitle: false,
      titleTextStyle: TextStyle(fontSize: 20, fontWeight: FontWeight.w700, color: AppColors.ink),
      iconTheme: IconThemeData(color: AppColors.ink),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: Colors.white,
      isDense: true,
      contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 13),
      border: fieldBorder,
      enabledBorder: fieldBorder,
      focusedBorder: fieldBorder.copyWith(borderSide: const BorderSide(color: Color(0xFFE0A800), width: 2)),
      errorBorder: fieldBorder.copyWith(borderSide: const BorderSide(color: AppColors.redText, width: 2)),
      focusedErrorBorder: fieldBorder.copyWith(borderSide: const BorderSide(color: AppColors.redText, width: 2)),
      hintStyle: const TextStyle(color: Color(0xFF8A8A8A)),
      errorStyle: const TextStyle(color: AppColors.redText, fontSize: 11.5),
    ),
    switchTheme: SwitchThemeData(
      thumbColor: const WidgetStatePropertyAll(Colors.white),
      trackColor: WidgetStateProperty.resolveWith((s) => s.contains(WidgetState.selected) ? AppColors.yellow : AppColors.track),
      trackOutlineColor: const WidgetStatePropertyAll(Colors.transparent),
    ),
    snackBarTheme: const SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: AppColors.ink,
      contentTextStyle: TextStyle(color: Colors.white, fontWeight: FontWeight.w600),
      shape: RoundedRectangleBorder(borderRadius: AppRadius.button),
    ),
    bottomSheetTheme: const BottomSheetThemeData(
      backgroundColor: Colors.white,
      surfaceTintColor: Colors.white,
      showDragHandle: true,
      dragHandleColor: AppColors.ink,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(22))),
    ),
    dividerTheme: const DividerThemeData(color: AppColors.line, thickness: 2, space: 0),
    progressIndicatorTheme: const ProgressIndicatorThemeData(color: AppColors.ink),
  );
}
