import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../core/security/validators.dart';
import '../core/widgets/main_shell.dart';
import '../domain/models.dart';
import '../features/auth/auth_controller.dart';
import '../features/auth/auth_screens.dart';
import '../features/chat/chat.dart';
import '../features/listings/boost_screen.dart';
import '../features/listings/my_properties_screen.dart';
import '../features/listings/post_property_screen.dart';
import '../features/notifications/notifications.dart';
import '../features/profile/profile.dart';
import '../features/properties/home_screen.dart';
import '../features/properties/property_details_screen.dart';
import '../features/rent/rent.dart';
import '../features/requirements/requirements.dart';
import '../features/visits/visits.dart';

class _AuthListenable extends ChangeNotifier {
  void ping() => notifyListeners();
}

const _authRoutes = {'/signup', '/login', '/otp'};

/// Route guard:
///  * while the session is being restored → splash only;
///  * signed out → only sign-up / log-in / OTP;
///  * signed in → never back to auth screens;
///  * every `:id` in a path must be a safe id, otherwise → home.
final routerProvider = Provider<GoRouter>((ref) {
  final listenable = _AuthListenable();
  ref.listen(authControllerProvider, (_, __) => listenable.ping());
  ref.onDispose(listenable.dispose);

  String? guard(BuildContext context, GoRouterState state) {
    final auth = ref.read(authControllerProvider);
    final loc = state.matchedLocation;
    if (auth.status == AuthStatus.unknown) return loc == '/splash' ? null : '/splash';
    final signedIn = auth.status == AuthStatus.signedIn;
    if (!signedIn) {
      if (loc == '/otp' && auth.otpTarget == null) return '/login';
      return _authRoutes.contains(loc) ? null : '/signup';
    }
    if (_authRoutes.contains(loc) || loc == '/splash') return '/home';
    for (final v in state.pathParameters.values) {
      if (!Validators.isSafeId(v)) return '/home';
    }
    return null;
  }

  String id(GoRouterState s) => s.pathParameters['id']!;

  return GoRouter(
    initialLocation: '/splash',
    refreshListenable: listenable,
    redirect: guard,
    errorBuilder: (c, s) => const _NotFound(),
    routes: [
      GoRoute(path: '/splash', builder: (c, s) => const SplashScreen()),
      GoRoute(path: '/signup', builder: (c, s) => const SignupScreen()),
      GoRoute(path: '/login', builder: (c, s) => const LoginScreen()),
      GoRoute(path: '/otp', builder: (c, s) => const OtpScreen()),
      StatefulShellRoute.indexedStack(
        builder: (c, s, shell) => MainShell(shell: shell),
        branches: [
          StatefulShellBranch(routes: [GoRoute(path: '/home', builder: (c, s) => const HomeScreen())]),
          StatefulShellBranch(routes: [GoRoute(path: '/my-properties', builder: (c, s) => const MyPropertiesScreen())]),
          StatefulShellBranch(routes: [GoRoute(path: '/chats', builder: (c, s) => const ChatsScreen())]),
          StatefulShellBranch(routes: [GoRoute(path: '/profile', builder: (c, s) => const ProfileScreen())]),
        ],
      ),
      GoRoute(path: '/property/:id', builder: (c, s) => PropertyDetailsScreen(id: id(s))),
      GoRoute(path: '/notifications', builder: (c, s) => const NotificationsScreen()),
      GoRoute(path: '/requirements', builder: (c, s) => const RequirementsScreen()),
      GoRoute(path: '/requirements/new', builder: (c, s) => const RequirementFormScreen()),
      GoRoute(
        path: '/requirements/:id/edit',
        builder: (c, s) => RequirementFormScreen(existing: s.extra is Requirement ? s.extra! as Requirement : null),
      ),
      GoRoute(
        path: '/post',
        builder: (c, s) {
          final edit = s.uri.queryParameters['edit'];
          return PostPropertyScreen(editId: Validators.isSafeId(edit) ? edit : null);
        },
      ),
      GoRoute(path: '/listing/:id/boost', builder: (c, s) => BoostScreen(propertyId: id(s))),
      GoRoute(path: '/listing/:id/visits', builder: (c, s) => VisitRequestsScreen(propertyId: id(s))),
      GoRoute(path: '/rent/:id', builder: (c, s) => RentRecordScreen(id: id(s))),
      GoRoute(path: '/chat/:id', builder: (c, s) => ChatScreen(threadId: id(s))),
      GoRoute(path: '/favourites', builder: (c, s) => const FavouritesScreen()),
      GoRoute(
        path: '/report',
        builder: (c, s) {
          final pid = s.uri.queryParameters['propertyId'];
          return ReportScreen(propertyId: Validators.isSafeId(pid) ? pid : null);
        },
      ),
    ],
  );
});

class _NotFound extends StatelessWidget {
  const _NotFound();
  @override
  Widget build(BuildContext context) => Scaffold(
        body: Center(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            const Text('Page not found'),
            TextButton(onPressed: () => context.go('/home'), child: const Text('Go home')),
          ],),
        ),
      );
}
