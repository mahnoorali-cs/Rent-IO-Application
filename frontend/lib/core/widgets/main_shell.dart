import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../app/theme.dart';

/// Bottom navigation with 4 tabs; each tab keeps its own navigation stack.
class MainShell extends StatelessWidget {
  const MainShell({super.key, required this.shell});
  final StatefulNavigationShell shell;

  static const _tabs = [
    (Icons.home_outlined, 'Home'),
    (Icons.apartment_outlined, 'My properties'),
    (Icons.chat_bubble_outline, 'Chats'),
    (Icons.person_outline, 'Profile'),
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: shell,
      bottomNavigationBar: Container(
        decoration: const BoxDecoration(color: Colors.white, border: Border(top: BorderSide(color: AppColors.ink, width: 2))),
        child: SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(6, 6, 6, 4),
            child: Row(
              children: [
                for (var i = 0; i < _tabs.length; i++)
                  Expanded(
                    child: Semantics(
                      selected: i == shell.currentIndex,
                      button: true,
                      label: _tabs[i].$2,
                      child: InkWell(
                        borderRadius: BorderRadius.circular(12),
                        onTap: () => shell.goBranch(i, initialLocation: i == shell.currentIndex),
                        child: SizedBox(
                          height: 56,
                          child: Column(
                            mainAxisAlignment: MainAxisAlignment.center,
                            children: [
                              AnimatedContainer(
                                duration: const Duration(milliseconds: 150),
                                padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
                                decoration: BoxDecoration(
                                  color: i == shell.currentIndex ? AppColors.yellow : Colors.transparent,
                                  borderRadius: BorderRadius.circular(999),
                                  boxShadow: i == shell.currentIndex ? AppShadows.soft : null,
                                ),
                                child: Icon(_tabs[i].$1, size: 21),
                              ),
                              const SizedBox(height: 3),
                              Text(
                                _tabs[i].$2,
                                style: TextStyle(fontSize: 11, fontWeight: i == shell.currentIndex ? FontWeight.w700 : FontWeight.w600),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
