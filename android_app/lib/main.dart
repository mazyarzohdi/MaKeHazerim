import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'core/utils/persian_utils.dart';
import 'ui/app_shell.dart';
import 'ui/core/app_controller.dart';
import 'ui/core/theme/app_theme.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  SystemChrome.setSystemUIOverlayStyle(const SystemUiOverlayStyle(
    statusBarColor: Colors.transparent,
    statusBarIconBrightness: Brightness.light,
    systemNavigationBarColor: Color(0xFF0B0E14),
    systemNavigationBarIconBrightness: Brightness.light,
  ));

  final controller = AppController();
  await controller.init();
  runApp(MaKeHazerimApp(controller: controller));
}

class MaKeHazerimApp extends StatelessWidget {
  const MaKeHazerimApp({super.key, required this.controller});

  final AppController controller;

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: controller,
      builder: (context, _) {
        final palette = AppPalette.resolve(
          isDark: controller.settings.isDark,
          accentTheme: controller.settings.accentTheme,
        );
        final theme = AppThemeBuilder.build(palette);

        return MaterialApp(
          title: appNameFa,
          debugShowCheckedModeBanner: false,
          locale: const Locale('fa', 'IR'),
          supportedLocales: const [
            Locale('fa', 'IR'),
            Locale('en', 'US'),
          ],
          localizationsDelegates: const [
            GlobalMaterialLocalizations.delegate,
            GlobalWidgetsLocalizations.delegate,
            GlobalCupertinoLocalizations.delegate,
          ],
          theme: theme,
          builder: (context, child) {
            final mq = MediaQuery.of(context);
            return Directionality(
              textDirection: TextDirection.rtl,
              child: MediaQuery(
                data: mq.copyWith(
                  textScaler: TextScaler.linear(controller.settings.fontScale),
                ),
                child: child ?? const SizedBox.shrink(),
              ),
            );
          },
          home: AppShell(controller: controller),
        );
      },
    );
  }
}
