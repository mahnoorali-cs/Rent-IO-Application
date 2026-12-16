import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'app/app.dart';
import 'core/config/env.dart';
import 'core/utils/log.dart';

void main() {
  runZonedGuarded(() {
    WidgetsFlutterBinding.ensureInitialized();
    Env.assertSecure();

    // Never show Flutter's red error screen (it can expose internals) in release.
    if (kReleaseMode) {
      ErrorWidget.builder = (_) => const Material(child: Center(child: Text('Something went wrong')));
    }
    FlutterError.onError = (details) {
      Log.e('flutter error', details.exception);
      if (kDebugMode) FlutterError.presentError(details);
    };

    SystemChrome.setPreferredOrientations([DeviceOrientation.portraitUp]);
    runApp(const ProviderScope(child: RentIoApp()));
  }, (error, stack) => Log.e('uncaught', error),);
}
