import 'dart:convert';
import 'dart:typed_data';

import 'package:html/parser.dart' as html_parser;

import '../../domain/models/app_models.dart';
import 'http_cookie_client.dart';
import 'vadana_service.dart';

const String quizApiBase = 'https://quiz.ec.iau.ir/api';

final RegExp _imgSrcRe = RegExp(r'''<img\b[^>]*\bsrc=["']([^"']+)["']''', caseSensitive: false);

String _extractQuestionImageUrl(Map<String, dynamic> rawQ, String titleText) {
  var rawVal = '';
  for (final key in const [
    'image_url',
    'image',
    'img',
    'picture',
    'photo',
    'media_url',
    'file_url',
    'attachment',
  ]) {
    dynamic val = rawQ[key];
    if (val is Map) {
      val = val['url'] ?? val['src'] ?? val['path'] ?? '';
    }
    if (val is String && val.trim().isNotEmpty) {
      rawVal = val.trim();
      break;
    }
  }
  if (rawVal.isEmpty && titleText.isNotEmpty) {
    final m = _imgSrcRe.firstMatch(titleText);
    if (m != null) rawVal = (m.group(1) ?? '').trim();
  }
  if (rawVal.isEmpty) return '';
  if (rawVal.startsWith('data:image/')) return rawVal;
  return Uri.parse('https://quiz.ec.iau.ir/').resolve(rawVal).toString();
}

String _extractApiError(dynamic data, String fallback) {
  if (data is Map) {
    final err = data['error'];
    if (err is Map && err['message'] != null && err['message'].toString().isNotEmpty) {
      return err['message'].toString();
    }
    if (data['message'] != null && data['message'].toString().isNotEmpty) {
      return data['message'].toString();
    }
  }
  return fallback;
}

class QuizApiService {
  final HttpCookieClient http = HttpCookieClient();

  Future<({List<QuizInfo> quizzes, List<String> warnings})> scanCourseQuizzes(
    VadanaClient vadana,
    List<CourseInfo> courses,
  ) async {
    final quizzes = <QuizInfo>[];
    final warnings = <String>[];
    final seenUrls = <String>{};

    for (final course in courses) {
      HttpSessionResponse resp;
      try {
        resp = await vadana.http.request(
          'GET',
          course.url,
          timeout: const Duration(seconds: 20),
          retries: 2,
        );
      } catch (e) {
        warnings.add('خطا در بررسی درس «${course.title}»: $e');
        continue;
      }

      if (resp.statusCode >= 400) {
        warnings.add('درس «${course.title}» با کد HTTP ${resp.statusCode} برگشت.');
        continue;
      }
      if (vadana.isLoginPage(resp.finalUrl, resp.bodyText)) {
        vadana.loggedIn = false;
        throw Exception('SESSION_EXPIRED');
      }

      final doc = html_parser.parse(resp.bodyText);
      final baseUri = Uri.parse(resp.finalUrl);

      for (final blk in doc.querySelectorAll('.courseBlock')) {
        final a = blk.querySelectorAll('a[href]').where((el) {
          final h = (el.attributes['href'] ?? '').toLowerCase();
          return h.contains('local/zabanquiz/join.php');
        }).firstOrNull;
        if (a == null) continue;
        final fullU = baseUri.resolve(a.attributes['href']!).toString();
        if (!seenUrls.add(fullU)) continue;
        final tEl = blk.querySelector('.courseBlockRightInfoTop');
        final sEl = blk.querySelector('.courseBlockRightInfoBottom');
        final title = (tEl?.text ?? 'آزمون آنلاین').replaceAll(RegExp(r'\s+'), ' ').trim();
        final status = (sEl?.text ?? '').replaceAll(RegExp(r'\s+'), ' ').trim();
        quizzes.add(QuizInfo(
          courseId: course.courseId,
          courseTitle: course.title,
          title: title.isEmpty ? 'آزمون آنلاین' : title,
          statusText: status,
          joinUrl: fullU,
          kind: 'zabanquiz',
        ));
      }

      for (final a in doc.querySelectorAll('a[href]')) {
        final h = a.attributes['href'] ?? '';
        final low = h.toLowerCase();
        if (low.contains('local/zabanquiz/join.php')) {
          final fullU = baseUri.resolve(h).toString();
          if (!seenUrls.add(fullU)) continue;
          final txt = a.text.replaceAll(RegExp(r'\s+'), ' ').trim();
          quizzes.add(QuizInfo(
            courseId: course.courseId,
            courseTitle: course.title,
            title: txt.isEmpty ? 'آزمون آنلاین' : txt,
            statusText: '',
            joinUrl: fullU,
            kind: 'zabanquiz',
          ));
        } else if (RegExp(r'mod/quiz/view\.php\?.*id=\d+', caseSensitive: false).hasMatch(h)) {
          final fullU = baseUri.resolve(h).toString();
          if (!seenUrls.add(fullU)) continue;
          final txt = a.text.replaceAll(RegExp(r'\s+'), ' ').trim();
          quizzes.add(QuizInfo(
            courseId: course.courseId,
            courseTitle: course.title,
            title: txt.isEmpty ? 'آزمون مودل' : txt,
            statusText: 'آزمون مودل (مرورگر)',
            joinUrl: fullU,
            kind: 'moodle_quiz',
          ));
        }
      }
    }
    return (quizzes: quizzes, warnings: warnings);
  }

  /// Read-only SSO token exchange: loads exam rules WITHOUT consuming an attempt!
  Future<QuizSessionInfo> loadQuizDetails(VadanaClient vadana, QuizInfo quiz) async {
    final resp = await vadana.http.request(
      'GET',
      quiz.joinUrl,
      followRedirects: false,
      timeout: const Duration(seconds: 20),
      retries: 2,
    );
    final loc = resp.headers['location'] ?? '';
    if (loc.isEmpty) {
      throw Exception('لینک انتقال به سامانه آزمون از وادانا دریافت نشد.');
    }
    final lowLoc = loc.toLowerCase();
    if (lowLoc.contains('/login/') || lowLoc.contains('/local/vadanalogin/')) {
      vadana.loggedIn = false;
      throw Exception('SESSION_EXPIRED');
    }

    final parsed = Uri.parse(loc);
    final ssoToken = parsed.path.replaceAll(RegExp(r'^/+|/+$'), '');
    if (ssoToken.isEmpty || !ssoToken.contains('.')) {
      throw Exception('توکن ورود به سامانه آزمون نامعتبر است.');
    }

    final auth = await http.requestJson(
      'POST',
      '$quizApiBase/auth/login',
      jsonBody: {'token': ssoToken},
      timeout: const Duration(seconds: 20),
      retries: 2,
    );
    if (auth.statusCode >= 400 || auth.json is! Map || (auth.json['app_token'] ?? '').toString().isEmpty) {
      throw Exception(_extractApiError(auth.json, 'ورود به سامانه آزمون ناموفق بود (HTTP ${auth.statusCode})'));
    }

    final data = Map<String, dynamic>.from(auth.json as Map);
    final exam = data['exam'] is Map ? Map<String, dynamic>.from(data['exam']) : <String, dynamic>{};
    final user = data['user'] is Map ? Map<String, dynamic>.from(data['user']) : <String, dynamic>{};

    return QuizSessionInfo(
      quiz: quiz,
      appToken: data['app_token'].toString(),
      studentName: (user['name'] ?? '').toString(),
      studentNumber: (user['student_number'] ?? '').toString(),
      examId: (exam['exam_id'] as num?)?.toInt() ?? 0,
      examTitle: (exam['title'] ?? quiz.title).toString(),
      durationMinutes: (exam['duration_minutes'] as num?)?.toInt() ?? 0,
      totalQuestions: (exam['total_questions'] as num?)?.toInt() ?? 0,
      allowBacktracking: exam['allow_backtracking'] == true,
      rules: ((exam['rules'] as List?) ?? const []).map((e) => e.toString()).toList(),
      expiresAt: (data['expires_at'] as num?)?.toInt() ?? 0,
    );
  }

  /// Starts or resumes an attempt (POST /api/exam/start). Only call on explicit user confirmation!
  Future<QuizAttemptState> startAttempt(String appToken) async {
    final res = await http.requestJson(
      'POST',
      '$quizApiBase/exam/start',
      headers: {'Authorization': 'Bearer $appToken'},
      timeout: const Duration(seconds: 25),
      retries: 1,
    );
    if (res.statusCode == 401) throw Exception('QUIZ_UNAUTHORIZED');
    if (res.statusCode >= 400 || res.json is! Map) {
      if (res.json is Map) {
        final st = (res.json['status'] ?? '').toString().toLowerCase();
        if (st == 'compeleted' || st == 'completed') throw Exception('EXAM_COMPLETED');
      }
      throw Exception(_extractApiError(res.json, 'شروع آزمون ناموفق بود (HTTP ${res.statusCode})'));
    }

    final data = Map<String, dynamic>.from(res.json as Map);
    final questions = <QuizQuestion>[];
    final rawQs = (data['questions'] as List?) ?? const [];
    for (final raw in rawQs) {
      if (raw is! Map) continue;
      final qm = Map<String, dynamic>.from(raw);
      final opts = ((qm['options'] as List?) ?? const [])
          .whereType<Map>()
          .map((o) => QuizOption(
                id: (o['id'] ?? '').toString(),
                text: (o['text'] ?? '').toString(),
              ))
          .toList();
      final qTitle = (qm['title'] ?? '').toString();
      questions.add(QuizQuestion(
        id: (qm['id'] ?? '').toString(),
        number: (qm['number'] as num?)?.toInt() ?? (questions.length + 1),
        title: qTitle,
        options: opts,
        imageUrl: _extractQuestionImageUrl(qm, qTitle),
      ));
    }
    questions.sort((a, b) => a.number.compareTo(b.number));

    final saved = <String, String>{};
    if (data['saved_answers'] is Map) {
      (data['saved_answers'] as Map).forEach((k, v) {
        if (v != null && v.toString().isNotEmpty) {
          saved[k.toString()] = v.toString();
        }
      });
    }

    return QuizAttemptState(
      attemptId: (data['attempt_id'] ?? '').toString(),
      remainingTimeSeconds: ((data['remaining_time_seconds'] as num?)?.toInt() ?? 0).clamp(0, 86400),
      currentSequence: (data['current_sequence'] as num?)?.toInt() ?? 0,
      allowBacktracking: data['allow_backtracking'] == true,
      questions: questions,
      savedAnswers: saved,
      fetchedAt: DateTime.now(),
    );
  }

  Future<void> saveBatch(String appToken, List<Map<String, dynamic>> answers) async {
    final payload = answers
        .map((a) => {
              'question_id': a['question_id'],
              'selected_id': (a['selected_id'] != null && a['selected_id'].toString().isNotEmpty)
                  ? a['selected_id'].toString()
                  : null,
              'sequence': a['sequence'],
            })
        .toList();
    final res = await http.requestJson(
      'POST',
      '$quizApiBase/exam/save-batch',
      jsonBody: {'answers': payload},
      headers: {'Authorization': 'Bearer $appToken'},
      timeout: const Duration(seconds: 20),
      retries: 1,
    );
    if (res.statusCode == 401) throw Exception('QUIZ_UNAUTHORIZED');
    if (res.statusCode >= 400) {
      throw Exception(_extractApiError(res.json, 'خطا در ذخیره پاسخ‌ها (HTTP ${res.statusCode})'));
    }
  }

  Future<String> finishAttempt(
    String appToken,
    int finalSequence,
    List<Map<String, dynamic>> answers,
  ) async {
    final formatted = answers.map((a) {
      final rawSel = a['selected_id']?.toString().trim() ?? '';
      return {
        'question_id': a['question_id'],
        'sequence': a['sequence'],
        'selected_id': rawSel.isEmpty ? null : int.tryParse(rawSel),
      };
    }).toList();

    final res = await http.requestJson(
      'POST',
      '$quizApiBase/exam/finish',
      jsonBody: {'final_sequence': finalSequence, 'answers': formatted},
      headers: {'Authorization': 'Bearer $appToken'},
      timeout: const Duration(seconds: 25),
      retries: 1,
    );
    if (res.statusCode == 401) throw Exception('QUIZ_UNAUTHORIZED');
    if (res.statusCode >= 400) {
      throw Exception(_extractApiError(res.json, 'خطا در ثبت نهایی آزمون (HTTP ${res.statusCode})'));
    }
    if (res.json is Map && (res.json['message'] ?? '').toString().isNotEmpty) {
      return res.json['message'].toString();
    }
    return 'آزمون با موفقیت ثبت شد.';
  }

  Future<Uint8List> fetchMediaBytes(String url) async {
    final clean = url.trim();
    if (clean.isEmpty) return Uint8List(0);
    if (clean.startsWith('data:image/') && clean.contains(';base64,')) {
      try {
        return base64Decode(clean.split(';base64,').last);
      } catch (_) {
        return Uint8List(0);
      }
    }
    final resp = await http.request('GET', clean, timeout: const Duration(seconds: 15), retries: 1);
    if (resp.statusCode >= 400) {
      throw Exception('HTTP ${resp.statusCode}');
    }
    return Uint8List.fromList(resp.bodyBytes);
  }
}
