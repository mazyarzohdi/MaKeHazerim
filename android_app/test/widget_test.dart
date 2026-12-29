import 'dart:io';
import 'dart:typed_data';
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
import 'package:makehazerim/data/services/whiteboard_renderer.dart';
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

  const iconCandidates = [
    r'C:\src\flutter\bin\cache\artifacts\material_fonts\MaterialIcons-Regular.otf',
    r'C:\flutter\bin\cache\artifacts\material_fonts\MaterialIcons-Regular.otf',
  ];
  for (final p in iconCandidates) {
    final f = File(p);
    if (f.existsSync()) {
      final iconLoader = FontLoader('MaterialIcons');
      final bytes = await f.readAsBytes();
      iconLoader.addFont(Future<ByteData>.value(ByteData.sublistView(bytes)));
      await iconLoader.load();
      break;
    }
  }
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

    test('Share Pod protocol helpers normalize AMF0 floats, Persian PDF URLs, WB8 & binary packets', () async {
      // AMF0 float IDs
      expect(normalizeAcId(15.0), '15');
      expect(normalizeAcId('15.0'), '15');
      expect(normalizeAcId(0.0), '0');
      expect(normalizeAcId(null), '');
      expect(extractPdfPageFromMemento('|tPgNum-14|zoom-100'), 15);

      // Exact Screenshot 1 PDF downloadUrl reconstruction + percent-encoding
      const pdfName = 'فصل4 _ هالیدی _ ویرایش 10 _ حرکت دو و سه بعدی.PDF';
      final urls = buildAcDocumentCandidateUrls(
        host: 'vadavc10.ec.iau.ir',
        baseUrl: 'https://vadavc10.ec.iau.ir/r3555/',
        ticket: 'tkt_test',
        doc: {
          'theType': 'pdf2swf',
          'theName': pdfName,
          'contentOutputPath': '/_a123/p456/output/',
          'downloadUrl': '/system/download?download-url=/_a123/p456/output/&name=$pdfName',
          'theUrl': '/_a123/p456/output/slides.swf',
        },
        isPdf: true,
      );
      expect(urls, isNotEmpty);
      expect(urls.first, startsWith('https://vadavc10.ec.iau.ir/_a123/p456/output/'));
      expect(urls.first.contains(' '), isFalse);
      expect(urls.first, contains('%D9%81%D8%B5%D9%844%20'));

      // Binary NetStream packet parser (audio pkt=3 & video pkt=4)
      final nsBytes = 'nsID_7'.codeUnits;
      final pkt = Uint8List(9 + nsBytes.length + 4);
      pkt[0] = nsPktAudio;
      final bd = ByteData.sublistView(pkt);
      bd.setInt32(1, 1234, Endian.big);
      bd.setInt32(5, nsBytes.length, Endian.big);
      pkt.setRange(9, 9 + nsBytes.length, nsBytes);
      pkt.setRange(9 + nsBytes.length, pkt.length, const [0x42, 1, 2, 3]);
      final parsed = parseWsBinaryNsPacket(pkt);
      expect(parsed, isNotNull);
      expect(parsed!.pktType, nsPktAudio);
      expect(parsed.nsId, 'nsID_7');
      expect(parsed.payload.length, 4);

      // WB8 normalized [0..1] pts & arrow rendering to real PNG bytes
      final wb = WhiteboardCanvasRenderer(defaultWidth: 320, defaultHeight: 240);
      wb.setShape('s1', {
        'type': 'pen',
        'x': 100,
        'y': 100,
        'width': 400,
        'height': 200,
        'strokeCol': 0xFF0000,
        'strokeWeight': 5,
        'alpha': 1.0,
        'pts': [
          {'x': 0.0, 'y': 0.5},
          {'x': 0.5, 'y': 0.2},
          {'x': 1.0, 'y': 0.8},
        ],
      });
      wb.setShape('s2', {
        'type': 'line',
        'x': 200,
        'y': 120,
        'width': 200,
        'height': 100,
        'basePercentX': 0.0,
        'basePercentY': 0.5,
        'headPercentX': 1.0,
        'headPercentY': 0.5,
        'arrows': 'arrow_head',
        'strokeCol': 0x00CC00,
        'strokeWeight': 4,
      });
      final rendered = await wb.render();
      expect(rendered.ok, isTrue);
      expect(detectImageMime(rendered.bytes), 'image/png');
      expect(rendered.width, 320);
      expect(rendered.height, 240);

      // Default auto-repeat must be ON (v0.1.3+)
      expect(AccountConfig(id: 'x', label: 'test').autoRepeat, isTrue);
      expect(AccountConfig.fromJson({'id': 'x', 'label': 'test'}).autoRepeat, isTrue);
      expect(
        AccountConfig.fromJson({'id': 'x', 'label': 'test', 'auto_repeat': false}).autoRepeat,
        isFalse,
      );
    });

    test('v0.1.3: ClassMicState defaults and copyWith transitions', () {
      const s0 = ClassMicState();
      expect(s0.handRaised, isFalse);
      expect(s0.hasMicRights, isFalse);
      expect(s0.micConnected, isFalse);
      expect(s0.micMuted, isFalse);
      expect(s0.micLevel, 0.0);

      final s1 = s0.copyWith(
        handRaised: true,
        hasMicRights: true,
        micConnected: true,
        micMuted: false,
        micLevel: 0.72,
      );
      expect(s1.handRaised, isTrue);
      expect(s1.hasMicRights, isTrue);
      expect(s1.micConnected, isTrue);
      expect(s1.micMuted, isFalse);
      expect(s1.micLevel, 0.72);
    });

    test('v0.1.2: RepeatDetector English case-insensitive & Persian normalization', () {
      final det = RepeatDetector(
        enabled: true,
        threshold: 3,
        windowSeconds: 60,
        cooldownSeconds: 120,
        distinctUsers: true,
      );
      expect(det.record(podId: '1', rawText: 'Present', senderKey: 'u1', nowSeconds: 100), isNull);
      expect(det.record(podId: '1', rawText: 'PRESENT!', senderKey: 'u2', nowSeconds: 105), isNull);
      final enReply = det.record(podId: '1', rawText: 'present...', senderKey: 'u3', nowSeconds: 110);
      expect(enReply, isNotNull);
      expect(enReply!.toLowerCase(), 'present');
      expect(det.lastStatus['state'], 'sent');

      det.reset();
      expect(det.record(podId: '1', rawText: 'خسته‌نباشید!', senderKey: 'u1', nowSeconds: 200), isNull);
      expect(det.record(podId: '1', rawText: 'خسته نباشيد', senderKey: 'u2', nowSeconds: 204), isNull);
      final faReply = det.record(podId: '1', rawText: 'خسته نباشیدد.', senderKey: 'u3', nowSeconds: 208);
      expect(faReply, isNotNull);

      expect(normalizeChatText('سلاااام!!!'), 'سلام');
      expect(normalizeChatText('سلامم'), 'سلام');
      expect(normalizeChatText('YESSS!'), 'yes');
      expect(normalizeChatText('Hello'), normalizeChatText('HELLOOO!'));
      expect(normalizeChatText('۱'), normalizeChatText('1'));
    });

    test('v0.1.2: Gallery smart sorting & ChatHistoryRepository persistence', () async {
      final dummy = Uint8List.fromList(const [1, 2, 3]);
      final rawItems = <SharedClassItem>[
        SharedClassItem(id: 'img1', podId: 'p1', podName: 'S', ctId: '1', kind: 'image', title: 'A', mime: 'image/png', imageBytes: dummy, width: 10, height: 10, whenStr: '10:00', seq: 1),
        SharedClassItem(id: 'pdf3', podId: 'p1', podName: 'S', ctId: '9', kind: 'pdf', title: 'P', mime: 'image/png', imageBytes: dummy, width: 10, height: 10, whenStr: '10:01', pageNum: 3, pageCount: 3, seq: 2),
        SharedClassItem(id: 'pdf1', podId: 'p1', podName: 'S', ctId: '9', kind: 'pdf', title: 'P', mime: 'image/png', imageBytes: dummy, width: 10, height: 10, whenStr: '10:02', pageNum: 1, pageCount: 3, seq: 3),
        SharedClassItem(id: 'pdf2', podId: 'p1', podName: 'S', ctId: '9', kind: 'pdf', title: 'P', mime: 'image/png', imageBytes: dummy, width: 10, height: 10, whenStr: '10:03', pageNum: 2, pageCount: 3, seq: 4),
        SharedClassItem(id: 'img2', podId: 'p1', podName: 'S', ctId: '2', kind: 'image', title: 'B', mime: 'image/png', imageBytes: dummy, width: 10, height: 10, whenStr: '10:04', seq: 5),
      ];
      expect(
        sortSharedClassItems(rawItems, mode: 'smart').map((e) => e.id).toList(),
        ['img1', 'pdf1', 'pdf2', 'pdf3', 'img2'],
      );
      expect(
        sortSharedClassItems(rawItems, mode: 'newest').map((e) => e.id).toList(),
        ['img2', 'pdf2', 'pdf1', 'pdf3', 'img1'],
      );

      final platform = AndroidPlatformService();
      final repo = ChatHistoryRepository(platform: platform);
      await repo.clearAccountHistory('test_hist_acc');
      final sid = repo.startOrResumeSession(
        'test_hist_acc',
        courseTitle: 'ریاضی تست',
        iranNow: DateTime(2026, 12, 29, 10, 0),
      );
      repo.appendMessage(
        'test_hist_acc',
        sid,
        const ChatMessage(
          id: 'k1',
          podId: '1',
          podName: 'Chat',
          whenStr: '10:01:00',
          sender: 'استاد',
          fromPid: '1',
          recipient: '',
          type: 0,
          label: 'همگانی',
          text: 'خوش آمدید',
          isHistory: false,
          isMe: false,
        ),
      );
      await repo.save(force: true);
      final repo2 = ChatHistoryRepository(platform: platform);
      await repo2.load();
      expect(repo2.getSessions('test_hist_acc').length, 1);
      final startup = repo2.getRecentMessagesForStartup('test_hist_acc');
      expect(startup.length, 2);
      expect(startup.first.isSessionDivider, isTrue);
      await repo2.clearAccountHistory('test_hist_acc');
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

      // Seed realistic shared PDF slide + live speaker so ClassMediaScreen & ChatClassMediaStrip are verified too
      final wbSeed = WhiteboardCanvasRenderer(defaultWidth: 320, defaultHeight: 200);
      wbSeed.setShape('s1', {
        'type': 'pen',
        'x': 80,
        'y': 80,
        'width': 400,
        'height': 180,
        'strokeCol': 0xFF2222,
        'strokeWeight': 5,
        'pts': [
          {'x': 0.0, 'y': 0.5},
          {'x': 1.0, 'y': 0.5},
        ],
      });
      final demoPng = await tester.runAsync(() => wbSeed.render());
      rt.sharedImages.add(SharedClassItem(
        id: 'pdf_5_15_p15',
        podId: '5',
        podName: 'Share 1',
        ctId: '15',
        kind: 'pdf',
        title: 'فصل4 _ هالیدی _ ویرایش 10 _ حرکت دو و سه بعدی.PDF',
        mime: 'image/png',
        imageBytes: demoPng!.bytes,
        width: demoPng.width,
        height: demoPng.height,
        whenStr: '08:30:00',
        pageNum: 15,
        pageCount: 16,
      ));
      rt.activeSharedId = 'pdf_5_15_p15';
      rt.voiceSpeakers.add(const VoiceSpeakerInfo(
        key: 'uid_1',
        uid: '1',
        name: 'دکتر مجتبی بابایی',
        isSpeaking: true,
        rms: 0.65,
      ));

      // Capture logged-out Live Chat first so top-left Vadana login button is verified visually
      ctrl.selectTab(0);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('vadana_top_login_button')), findsOneWidget);
      await captureIfEnabled('flutter_tab_0_logged_out');

      // Seed Vadana login & schedule/reports/gemini demo data for full visual verification
      rt.config.termUrl = 'https://vadana01.ec.iau.ir/p/4042';
      rt.config.studentId = '401000000';
      rt.config.studentName = 'دانشجوی نمونه';
      rt.config.automationEnabled = true;
      rt.config.cachedCourses.addAll([
        CourseInfo(
          courseId: 'c1',
          title: 'فیزیک پیش‌دانشگاهی (3555)',
          url: 'https://vadana01.ec.iau.ir/course/view.php?id=1',
          slots: const [ClassSlot(weekday: 0, startHour: 10, startMin: 0, endHour: 12, endMin: 0)],
        ),
        CourseInfo(
          courseId: 'c2',
          title: 'ریاضی عمومی ۱',
          url: 'https://vadana01.ec.iau.ir/course/view.php?id=2',
          slots: const [ClassSlot(weekday: 2, startHour: 14, startMin: 0, endHour: 16, endMin: 0)],
        ),
      ]);
      ctrl.geminiState = 'connected';
      ctrl.geminiStatusText = 'متصل';
      ctrl.audioLevel = 0.55;
      ctrl.geminiFeed.addAll(const [
        GeminiFeedEntry(
          id: 'g1',
          role: 'user',
          text: 'اسلاید الان استاد درباره چیه؟ خلاصه بگو',
          timeStr: '10:16:00',
        ),
        GeminiFeedEntry(
          id: 'g2',
          role: 'model',
          text: 'استاد در صفحه ۱۵ فصل چهارم هالیدی، «سرعت لحظه‌ای» را توضیح می‌دهد: بردار سرعت لحظه‌ای همواره مماس بر مسیر حرکت است.',
          timeStr: '10:16:12',
        ),
      ]);
      ctrl.reportsRepo.sessions.addAll([
        BotReportSession(
          id: 'r1',
          accountId: rt.config.id,
          accountLabel: rt.config.label,
          roomTitle: 'فیزیک پیش‌دانشگاهی (3555)',
          courseTitle: 'فیزیک پیش‌دانشگاهی (3555)',
          displayTitle: 'فیزیک پیش‌دانشگاهی (3555)',
          entryMode: 'auto',
          host: 'vadavc10.ec.iau.ir',
          adapter: 'Wi-Fi',
          localIp: '192.168.1.5',
          userName: 'دانشجوی نمونه',
          status: 'completed',
          jalaliFull: 'یکشنبه ۶ دی ۱۴۰۵',
          jalaliNum: '1405/10/06',
          joinIso: '2026-12-27T10:00:00',
          joinTime: '10:00:00',
          leaveTime: '11:45:00',
          joinEpochSec: 1000,
          durationSecs: 6300,
          sentMessages: [
            const BotSentMessage(
              kind: 'greeting',
              text: 'سلام استاد',
              podName: 'Chat',
              repeatCount: 0,
              time: '10:01',
              iso: '2026-12-27T10:01:00',
            ),
            const BotSentMessage(
              kind: 'auto_repeat',
              text: 'حاضرم',
              podName: 'Chat',
              repeatCount: 3,
              time: '10:20',
              iso: '2026-12-27T10:20:00',
            ),
          ],
        ),
        BotReportSession(
          id: 'r2',
          accountId: rt.config.id,
          accountLabel: rt.config.label,
          roomTitle: 'زبان انگلیسی عمومی',
          courseTitle: 'زبان انگلیسی عمومی',
          displayTitle: 'زبان انگلیسی عمومی',
          entryMode: 'manual',
          host: 'vadavc10.ec.iau.ir',
          adapter: 'Wi-Fi',
          localIp: '192.168.1.5',
          userName: 'دانشجوی نمونه',
          status: 'completed',
          jalaliFull: 'چهارشنبه ۲ دی ۱۴۰۵',
          jalaliNum: '1405/10/02',
          joinIso: '2026-12-23T08:30:00',
          joinTime: '08:30:00',
          leaveTime: '10:00:00',
          joinEpochSec: 2000,
          durationSecs: 5400,
        ),
      ]);

      for (var tab = 0; tab <= 7; tab++) {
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

    testWidgets('Shows top-left Vadana login button ONLY when no account is logged in', (tester) async {
      tester.view.physicalSize = const Size(393, 852);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);

      final ctrl = AppController();
      await tester.runAsync(() => ctrl.init(skipNetworkSync: true, startTicker: false));

      await tester.pumpWidget(MaKeHazerimApp(controller: ctrl));
      await tester.pumpAndSettle();

      // Logged out across all accounts -> button MUST appear on all 5 primary screens
      expect(ctrl.hasAnyVadanaLogin, isFalse);
      for (final tab in const [0, 2, 3, 4, 6]) {
        ctrl.selectTab(tab);
        await tester.pumpAndSettle();
        expect(
          find.byKey(const Key('vadana_top_login_button')),
          findsOneWidget,
          reason: 'Expected top-left Vadana login button on tab $tab when logged out',
        );
      }

      // Tapping the button jumps straight to Automation -> ورود وادانا (sub-tab 1)
      ctrl.selectTab(0);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('vadana_top_login_button')));
      await tester.pumpAndSettle();
      expect(ctrl.currentTabIndex, 2);
      expect(ctrl.automationSubTab, 1);
      expect(find.byKey(const Key('vadana_top_login_button')), findsNothing);

      // Once any account has a Vadana login, the button hides across ALL screens
      ctrl.activeRuntime.config.termUrl = 'https://vadana01.ec.iau.ir/p/4042';
      ctrl.activeRuntime.config.studentId = '401000000';
      ctrl.activeRuntime.config.studentName = 'دانشجو';
      for (final tab in const [0, 2, 3, 4, 6]) {
        ctrl.selectTab(tab);
        await tester.pumpAndSettle();
        expect(
          find.byKey(const Key('vadana_top_login_button')),
          findsNothing,
          reason: 'Expected top-left Vadana login button hidden on tab $tab once logged in',
        );
      }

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

    testWidgets('Android UX Redesign: Quick Bot Sheet, Settings Bot Category, Compact Classes & Gemini Shortcut',
        (tester) async {
      tester.view.physicalSize = const Size(360, 780);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);

      final ctrl = AppController();
      await tester.runAsync(() async {
        await _loadRealFonts();
        await ctrl.init(skipNetworkSync: true, startTicker: false);
      });

      await tester.pumpWidget(MaKeHazerimApp(controller: ctrl));
      await tester.pumpAndSettle();

      // 1. Live Chat 1-tap Quick Action Pills exist EVEN when disconnected (Bot, Hand, Mic, Slides)
      expect(find.byKey(const Key('live_chat_quick_bot_pill')), findsOneWidget);
      expect(find.byKey(const Key('live_chat_hand_pill')), findsOneWidget);
      expect(find.byKey(const Key('live_chat_mic_pill')), findsOneWidget);
      // Tapping Mic pill while disconnected opens the Voice & Mic Control Sheet with My Mic Card visible!
      await tester.tap(find.byKey(const Key('live_chat_mic_pill')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('voice_sheet_my_mic_card')), findsOneWidget);
      expect(find.text('درخواست اجازه صحبت از میزبان (دست بالا)'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await tester.tapAt(const Offset(10, 40));
      await tester.pumpAndSettle();

      // Account Switcher Sheet exposes explicit Delete button on every account row!
      await tester.tap(find.byKey(const Key('live_chat_account_pill')));
      await tester.pumpAndSettle();
      expect(find.byKey(Key('account_switcher_delete_${ctrl.activeRuntime.config.id}')), findsOneWidget);
      expect(tester.takeException(), isNull);
      await tester.tapAt(const Offset(10, 40));
      await tester.pumpAndSettle();

      // Removing a newly added account AND wiping/resetting the sole remaining account both succeed cleanly
      final beforeAdd = ctrl.allRuntimes.length;
      final second = await tester.runAsync(() => ctrl.addAccount('اکانت دوم'));
      expect(ctrl.allRuntimes.length, beforeAdd + 1);
      final removedSecond = await tester.runAsync(() => ctrl.removeAccount(second!.config.id));
      expect(removedSecond, isTrue);
      expect(ctrl.allRuntimes.length, beforeAdd);
      // Remove any extra accounts until only 1 remains, then verify wiping the sole account resets it cleanly
      while (ctrl.allRuntimes.length > 1) {
        await tester.runAsync(() => ctrl.removeAccount(ctrl.allRuntimes.last.config.id));
      }
      ctrl.activeRuntime.config.studentName = 'کاربر تست';
      final wipedSole = await tester.runAsync(() => ctrl.removeAccount(ctrl.activeRuntime.config.id));
      expect(wipedSole, isTrue);
      expect(ctrl.allRuntimes.length, 1);
      expect(ctrl.activeRuntime.config.studentName, isEmpty);
      expect(ctrl.activeRuntime.config.autoRepeat, isTrue);
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('live_chat_quick_bot_pill')));
      await tester.pumpAndSettle();
      expect(find.text('تنظیمات سریع ربات چت'), findsOneWidget);
      expect(find.text('حداقل تکرار'), findsOneWidget);
      expect(find.text('بازه زمانی'), findsOneWidget);
      expect(find.text('مکث ارسال'), findsOneWidget);
      expect(find.text('پیام ورود یک‌بار'), findsOneWidget);
      expect(tester.takeException(), isNull);

      // Dismiss bottom sheet
      await tester.tapAt(const Offset(10, 40));
      await tester.pumpAndSettle();

      // 2. Settings has categorized pills and exposes Bot Controls directly inside Settings
      ctrl.selectTab(6);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('settings_cat_bot')), findsOneWidget);
      expect(find.byKey(const Key('settings_cat_general')), findsOneWidget);
      expect(find.byKey(const Key('settings_cat_network')), findsOneWidget);
      expect(find.text('ربات تکرار خودکار'), findsOneWidget);
      expect(find.text('پیام ورود یک‌بار'), findsOneWidget);

      for (final cat in const ['general', 'network', 'media', 'gemini', 'all', 'bot']) {
        ctrl.setSettingsCategory(cat);
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull, reason: 'Overflow in Settings category $cat');
      }

      // 3. Gemini header direct «کلید و مدل» button jumps straight to Settings -> gemini
      ctrl.selectTab(4);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('gemini_key_model_btn')), findsOneWidget);
      await tester.tap(find.byKey(const Key('gemini_key_model_btn')));
      await tester.pumpAndSettle();
      expect(ctrl.currentTabIndex, 6);
      expect(ctrl.settingsCategory, 'gemini');
      expect(tester.takeException(), isNull);

      // 4. Streamlined Classes screen opens Timing and VPN Bypass sheets cleanly
      ctrl.selectTab(2);
      ctrl.setAutomationSubTab(0);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('automation_compact_card')), findsOneWidget);
      await tester.tap(find.byKey(const Key('automation_timing_btn')));
      await tester.pumpAndSettle();
      expect(find.text('۲ دق قبل (پیشنهادی)'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await tester.tapAt(const Offset(10, 40));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('automation_vpn_chip')));
      await tester.pumpAndSettle();
      expect(find.text('عبور مستقیم کلاس از VPN'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await tester.tapAt(const Offset(10, 40));
      await tester.pumpAndSettle();

      // 5. v0.1.3 Raise Hand & Class Mic controls in Live Chat & Voice Sheet
      final rt = ctrl.activeRuntime;
      rt.connState = 'connected';
      rt.connStatusText = 'متصل';
      rt.roomTitle = 'کلاس تست میکروفون';
      rt.micState = const ClassMicState(
        handRaised: false,
        hasMicRights: true,
        micConnected: false,
        micMuted: false,
      );
      ctrl.selectTab(0);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('live_chat_hand_pill')), findsOneWidget);
      expect(find.byKey(const Key('live_chat_mic_pill')), findsOneWidget);
      expect(find.text('اجازه صحبت'), findsOneWidget);
      expect(find.text('شروع صحبت'), findsOneWidget);
      expect(tester.takeException(), isNull);

      // Connected + speaking state + Voice Control Bottom Sheet shows My Mic Card
      rt.micState = const ClassMicState(
        handRaised: true,
        hasMicRights: true,
        micConnected: true,
        micMuted: false,
        micLevel: 0.55,
      );
      ctrl.setChatFilter('public');
      ctrl.setChatFilter('all');
      await tester.pumpAndSettle();
      expect(find.text('دست بالا'), findsOneWidget);
      expect(find.text('در حال صحبت'), findsOneWidget);

      // Long-pressing the mic pill (or tapping Class Voice) opens the Voice & Mic Control Bottom Sheet
      await tester.longPress(find.byKey(const Key('live_chat_mic_pill')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('voice_sheet_my_mic_card')), findsOneWidget);
      expect(find.text('میکروفون وصل و صدای شما در حال ارسال است'), findsOneWidget);
      expect(find.text('پایین آوردن دست (لغو درخواست)'), findsOneWidget);
      expect(find.text('قطع میکروفون'), findsOneWidget);
      expect(tester.takeException(), isNull);

      ctrl.dispose();
    });
  });
}
