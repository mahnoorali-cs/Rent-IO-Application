import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../features/auth/auth_controller.dart';
import '../features/chat/chat.dart';
import '../features/listings/listing_providers.dart';
import '../features/notifications/notifications.dart';
import '../features/properties/property_providers.dart';
import '../features/rent/rent.dart';
import '../features/requirements/requirements.dart';
import '../features/visits/visits.dart';
import 'router.dart';
import 'theme.dart';

class RentIoApp extends ConsumerWidget {
  const RentIoApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    // When the session ends, drop every cached piece of the previous user's
    // data so the next person on this device never sees it.
    ref.listen<AuthStatus>(authControllerProvider.select((s) => s.status), (prev, next) {
      if (prev == AuthStatus.signedIn && next == AuthStatus.signedOut) {
        ref
          ..invalidate(searchFiltersProvider)
          ..invalidate(searchResultsProvider)
          ..invalidate(propertyProvider)
          ..invalidate(favouritesProvider)
          ..invalidate(myListingsProvider)
          ..invalidate(rentalsProvider)
          ..invalidate(rentalProvider)
          ..invalidate(requirementsProvider)
          ..invalidate(notificationsProvider)
          ..invalidate(threadsProvider)
          ..invalidate(threadProvider)
          ..invalidate(chatMessagesProvider)
          ..invalidate(myVisitProvider)
          ..invalidate(propertyVisitsProvider);
      }
    });

    return MaterialApp.router(
      title: 'Rent IO',
      debugShowCheckedModeBanner: false,
      theme: buildTheme(),
      routerConfig: ref.watch(routerProvider),
      builder: (context, child) => MediaQuery(
        // Respect the user's text size but cap it so layouts never break.
        data: MediaQuery.of(context).copyWith(textScaler: MediaQuery.textScalerOf(context).clamp(maxScaleFactor: 1.3)),
        child: child ?? const SizedBox.shrink(),
      ),
    );
  }
}
