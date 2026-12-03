import 'package:flutter_test/flutter_test.dart';
import 'package:jeff_web/widgets/ai/jeff_rich.dart';
import 'package:jeff_web/widgets/figure_chat/verdict.dart';

void main() {
  group('ub:figure parsing', () {
    test('a budget figure keeps its items, biggest first', () {
      final segs = parseJeffMessage(
        'One concert did it.\n'
        '```ub:figure\n'
        '{"kind":"budget","cap":150,"items":[{"label":"iCloud","value":4.49},'
        '{"label":"Ticketek","value":189.90}]}\n'
        '```\n'
        'Rest.',
      );
      final fig = segs.whereType<JeffBudgetFigure>().single;
      expect(fig.cap, 150);
      expect(fig.items.first.label, 'Ticketek');
      expect(fig.total, closeTo(194.39, 0.001));
    });

    test('goal months parse, and an out-of-range eta is dropped', () {
      final segs = parseJeffMessage(
        '```ub:figure\n'
        '{"kind":"goal","saved":3450,"target":6000,"start":"2026-12",'
        '"eta":"2031-01","deadline":"2027-09"}\n```',
      );
      final fig = segs.whereType<JeffGoalFigure>().single;
      expect(fig.start, DateTime(2026, 12));
      expect(fig.eta, isNull);
      expect(fig.deadline, DateTime(2027, 9));
    });

    test('schedule items outside the window are dropped', () {
      final segs = parseJeffMessage(
        '```ub:figure\n'
        '{"kind":"schedule","start":"2026-12-03","end":"2026-12-10",'
        '"items":[{"date":"2026-12-03","label":"Bupa","value":186.40},'
        '{"date":"2026-12-20","label":"Later","value":10}]}\n```',
      );
      final fig = segs.whereType<JeffScheduleFigure>().single;
      expect(fig.items.map((i) => i.label), ['Bupa']);
    });

    test('a malformed or unknown figure is dropped, not shown raw', () {
      for (final body in [
        '{"kind":"budget","cap":150,"items":[]}',
        '{"kind":"pie","data":[]}',
        '{not json',
      ]) {
        final segs = parseJeffMessage('Hi.\n```ub:figure\n$body\n```');
        expect(segs.whereType<JeffFigureSpec>(), isEmpty, reason: body);
        expect(segs.whereType<JeffProse>().map((p) => p.text).join(), isNot(contains('ub:figure')));
      }
    });

    test('an unfinished figure is hidden while streaming', () {
      final segs = parseJeffMessage('Tokyo is calling.\n```ub:figure\n{"kind":"go');
      expect(segs.whereType<JeffProse>().single.text.trim(), 'Tokyo is calling.');
    });
  });

  group('verdict', () {
    test('is the first sentence, and money does not end it', () {
      final split = splitVerdict(r'$4.49 tipped you over. More here.');
      expect(split.verdict, r'$4.49 tipped you over.');
      expect(split.rest, 'More here.');
    });

    test('stops at the first line break', () {
      final split = splitVerdict('Four bills, all covered\nThe rest.');
      expect(split.verdict, 'Four bills, all covered');
      expect(split.rest, 'The rest.');
    });

    test('a first sentence too long for a headline stays body text', () {
      final long = 'word ' * 40;
      expect(splitVerdict(long).verdict, isNull);
    });

    test('a reply puts the verdict on its figure and keeps the rest', () {
      final reply = layoutReply(
        'One concert did it.\n'
        '```ub:figure\n'
        '{"kind":"budget","cap":150,"items":[{"label":"Ticketek","value":189.90}]}\n'
        '```\n'
        'Ticketek took it.',
      );
      expect(reply.verdict, 'One concert did it.');
      expect(reply.figure, isA<JeffBudgetFigure>());
      expect(reply.rest.whereType<JeffProse>().single.text.trim(), 'Ticketek took it.');
    });
  });
}
