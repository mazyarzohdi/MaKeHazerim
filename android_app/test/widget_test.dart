import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:makehazerim/core/utils/persian_utils.dart';
import 'package:makehazerim/data/repositories/persistence_repositories.dart';
import 'package:makehazerim/data/services/adobe_connect_service.dart';
import 'package:makehazerim/data/services/android_platform_service.dart';
import 'package:makehazerim/data/services/gemini_live_service.dart';
import 'package:makehazerim/data/services/quiz_api_service.dart';
import 'package:makehazerim/domain/models/app_models.dart';
import 'package:makehazerim/domain/services/auto_repeat_engine.dart';
import 'package:makehazerim/domain/services/exam_runner_controller.dart';
import 'package:makehazerim/domain/services/schedule_evaluator.dart';
import 'package:makehazerim/main.dart';
import 'package:makehazerim/ui/core/app_controller.dart';

Future<void> _loadRealFonts() async {
  final loader = FontLoader('Vazirmatn');
  for (final file in const [
    'assets/fonts/Vazirmatn-Regular.ttf',
    'assets/fonts/Vazirmatn-Medium.ttf',
    'assets/fonts/Vazirmatn-Bold.ttf',
    'assets/fonts/Vazirmatn-ExtraBold.ttf',
  ]) {
    final f = File(file);
    if (f.existsSync()) {
      final bytes = await f.readAsBytes();
      loader.addFont(Future<ByteData>.value(ByteData.sublistView(bytes)));
    }
  }
  await loader.load();
}

void main() {
  group('Persian, Jalali & Schedule Parsing', () {
    test('gregorianToJalali converts accurately', () {
      final j = gregorianToJalali(2026, 3, 21);
      expect(j.year, 1405);
      expect(j.month, 1);
      expect(j.day, 1);
    });

    test('parseScheduleText extracts Persian weekly class slots', () {
      final slots = parseScheduleText('شنبه از ساعت 08:00 تا 10:00 | دوشنبه ۱۴:۳۰ الی ۱۶:۰۰');
      expect(slots.length, 2);
      expect(slots[0].weekday, 0);
      expect(slots[0].startHour, 8);
      expect(slots[0].endHour, 10);
      expect(slots[1].weekday, 2);
      expect(slots[1].startHour, 14);
      expect(slots[1].startMin, 30);
    });
  });

  group('Adobe Connect URL & Auto-Repeat Engine', () {
    test('parseAdobeRoomUrl extracts host, path, and session', () {
      final parsed = parseAdobeRoomUrl(
        'https://vadavc99.ec.iau.ir/r12345/?session=sample_session_token_123&proto=true',
      );
      expect(parsed.host, 'vadavc99.ec.iau.ir');
      expect(parsed.path, '/r12345/');
      expect(parsed.session, 'sample_session_token_123');
    });

    test('RepeatDetector counts distinct users and respects global cooldown', () {
      final det = RepeatDetector(
        enabled: true,
        threshold: 3,
        windowSeconds: 60,
        cooldownSeconds: 120,
        distinctUsers: true,
      );
      expect(det.record(podId: '1', rawText: 'حاضر', senderKey: 'u1', nowSeconds: 100), isNull);
      expect(det.record(podId: '1', rawText: 'حاضر', senderKey: 'u1', nowSeconds: 102), isNull);
      expect(det.record(podId: '1', rawText: 'حاضر', senderKey: 'u2', nowSeconds: 105), isNull);
      expect(det.record(podId: '1', rawText: 'حاضر', senderKey: 'u3', nowSeconds: 110), 'حاضر');
      expect(det.record(podId: '1', rawText: 'سلام', senderKey: 'u1', nowSeconds: 120), isNull);
      expect(det.record(podId: '1', rawText: 'سلام', senderKey: 'u2', nowSeconds: 121), isNull);
      expect(det.record(podId: '1', rawText: 'سلام', senderKey: 'u3', nowSeconds: 122), isNull);
    });
  });

  group('Gemini Live Setup & Exam Runner Safety Guards', () {
    test('buildGeminiSetupPayload emits UPPERCASE thinkingLevel HIGH by default', () {
      final payload = buildGeminiSetupPayload(toolDeclarations: geminiAppToolDeclarations);
      final setup = payload['setup'] as Map<String, dynamic>;
      final gen = setup['generationConfig'] as Map<String, dynamic>;
      final tc = gen['thinkingConfig'] as Map<String, dynamic>;
      expect(setup['model'], 'models/gemini-live-1');
      expect(tc['thinkingLevel'], 'HIGH');
      expect((setup['tools'] as List).isNotEmpty, isTrue);
    });

    test('ExamRunnerController enforces text-first, anti-skip, stale lock & Auto Approve', () {
      final platform = AndroidPlatformService();
      final history = QuizHistoryRepository(platform: platform);
      final ec = ExamRunnerController(
        quizApi: QuizApiService(),
        historyRepo: history,
        iranNowGetter: () => DateTime(2026, 3, 21, 10, 0),
      );

      ec.loadAttemptState(
        QuizAttemptState(
          attemptId: 'att-1',
          remainingTimeSeconds: 900,
          currentSequence: 0,
          allowBacktracking: true,
          savedAnswers: const {},
          fetchedAt: DateTime.now(),
          questions: const [
            QuizQuestion(
              id: 'q1',
              number: 1,
              title: 'پایتخت ایران کدام است؟',
              options: [
                QuizOption(id: 'o1', text: 'اصفهان'),
                QuizOption(id: 'o2', text: 'تهران'),
              ],
            ),
            QuizQuestion(
              id: 'q2',
              number: 2,
              title: '2 + 2 = ?',
              options: [
                QuizOption(id: 'o3', text: '3'),
                QuizOption(id: 'o4', text: '4'),
              ],
            ),
          ],
        ),
        startTimer: false,
      );

      final blocked = ec.requestGeminiExamOption(questionNumber: 1, optionNumber: 2);
      expect(blocked['ok'], isFalse);
      expect(blocked['permission_required'], isTrue);

      ec.setAutoApprove(true);
      expect(ec.allowGeminiControl, isTrue);
      final prompt = ec.buildCurrentQuestionPrompt();
      expect(prompt, contains('پایتخت ایران کدام است؟'));
      expect(prompt, contains('Auto Approve'));
      expect(prompt, contains('رفتیم سؤال بعدی'));

      final skipBlocked = ec.requestGeminiExamNavigation(direction: 'next', questionNumber: 1);
      expect(skipBlocked['ok'], isFalse);
      expect(skipBlocked['skipped_prevented'], isTrue);

      final stale = ec.requestGeminiExamOption(questionNumber: 2, optionNumber: 2);
      expect(stale['ok'], isFalse);
      expect(stale['stale_question'], isTrue);

      final res = ec.requestGeminiExamOption(questionNumber: 1, optionNumber: 2);
      expect(res['ok'], isTrue);
      expect(res['status'], 'executed');
      expect(res['moved_to_next'], isTrue);
      expect(res['current_question_number'], 2);
      expect(res['next_question_title'], '2 + 2 = ?');
      expect(res['instruction'].toString(), contains('رفتیم سؤال بعدی'));

      ec.dispose();
    });
  });

  group('Responsive UI & Visual Smoke Tests', () {
    testWidgets('Renders all 7 screens + Active Exam cleanly on small 360x780 phone', (tester) async {
      tester.view.physicalSize = const Size(360, 780);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);

      final ctrl = AppController();
      await tester.runAsync(() async {
        await _loadRealFonts();
        await ctrl.init(skipNetworkSync: true, startTicker: false);
      });

      final boundaryKey = GlobalKey();
      await tester.pumpWidget(
        RepaintBoundary(
          key: boundaryKey,
          child: MaKeHazerimApp(controller: ctrl),
        ),
      );
      await tester.pumpAndSettle();

      // Seed realistic live preview data ONLY in-memory for visual/overflow checks
      final rt = ctrl.activeRuntime;
      rt.connState = 'connected';
      rt.connStatusText = 'متصل';
      rt.roomTitle = 'فیزیک عمومی ۱';
      rt.onlineUsers = 42;
      rt.messages.addAll(const [
        ChatMessage(
          id: 'm1',
          podId: '1',
          podName: 'Chat',
          whenStr: '08:26:00',
          sender: 'امیرحسین رضایی',
          fromPid: '10',
          recipient: '',
          type: 0,
          label: 'همگانی',
          text: 'سلام استاد، خسته نباشید',
          isHistory: false,
          isMe: false,
        ),
        ChatMessage(
          id: 'm2',
          podId: '1',
          podName: 'Chat',
          whenStr: '08:28:00',
          sender: 'ربات تکرار خودکار',
          fromPid: 'bot',
          recipient: '',
          type: 4,
          label: 'ربات تکرار',
          text: 'ارسال شد: حاضرم',
          isHistory: false,
          isMe: false,
          isAutoBot: true,
        ),
        ChatMessage(
          id: 'm3',
          podId: '1',
          podName: 'Chat',
          whenStr: '08:29:00',
          sender: 'من',
          fromPid: '1',
          recipient: '',
          type: 0,
          label: 'همگانی',
          text: 'حاضرم، ممنون استاد',
          isHistory: false,
          isMe: true,
        ),
      ]);

      final previewDir = Platform.environment['CAPTURE_UI_PREVIEW_DIR'] ?? '';

      Future<void> captureIfEnabled(String name) async {
        if (previewDir.isEmpty) return;
        await tester.runAsync(() async {
          final boundary = boundaryKey.currentContext!.findRenderObject() as RenderRepaintBoundary;
          final img = await boundary.toImage(pixelRatio: 2.0);
          final data = await img.toByteData(format: ui.ImageByteFormat.png);
          if (data != null) {
            final dir = Directory(previewDir);
            if (!dir.existsSync()) dir.createSync(recursive: true);
            await File('${dir.path}${Platform.pathSeparator}$name.png')
                .writeAsBytes(data.buffer.asUint8List());
          }
        });
      }

      for (var tab = 0; tab <= 6; tab++) {
        ctrl.selectTab(tab);
        await tester.pumpAndSettle();
        final err = tester.takeException();
        expect(err, isNull, reason: 'Layout overflow or error on tab $tab: $err');
        await captureIfEnabled('flutter_tab_$tab');
      }

      // Also verify Active Exam screen with pending Gemini approval banner
      ctrl.examController.loadAttemptState(
        QuizAttemptState(
          attemptId: 'demo',
          remainingTimeSeconds: 1122,
          currentSequence: 0,
          allowBacktracking: true,
          savedAnswers: const {},
          fetchedAt: DateTime.now(),
          questions: const [
            QuizQuestion(
              id: 'q9',
              number: 9,
              title: 'I helped myself to some _____ at breakfast and put it on my bread.',
              options: [
                QuizOption(id: 'o1', text: 'jam'),
                QuizOption(id: 'o2', text: 'menu'),
                QuizOption(id: 'o3', text: 'receipt'),
                QuizOption(id: 'o4', text: 'bill'),
              ],
            ),
          ],
        ),
        startTimer: false,
      );
      ctrl.examController.setGeminiAnswerControl(true);
      ctrl.examController.requestGeminiExamOption(questionNumber: 9, optionNumber: 1);
      ctrl.selectTab(3);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull, reason: 'Active exam overflow/error');
      await captureIfEnabled('flutter_active_exam');

      ctrl.dispose();
    });

    testWidgets('Renders tablet NavigationRail cleanly (900x700)', (tester) async {
      tester.view.physicalSize = const Size(900, 700);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);

      final ctrl = AppController();
      await tester.runAsync(() => ctrl.init(skipNetworkSync: true, startTicker: false));

      await tester.pumpWidget(MaKeHazerimApp(controller: ctrl));
      await tester.pumpAndSettle();

      expect(find.byType(NavigationRail), findsOneWidget);
      expect(tester.takeException(), isNull);

      ctrl.dispose();
    });
  });
}
