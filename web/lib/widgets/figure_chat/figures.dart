import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../ai/jeff_rich.dart';
import 'figure_style.dart';

/// Runs [builder] with a progress value that eases from 0 to 1 once, when the
/// figure first appears. Figures from history are drawn finished ([animate]
/// false), and so is everything when the platform asks for reduced motion.
class FigureEntrance extends StatelessWidget {
  const FigureEntrance({super.key, required this.animate, required this.builder});

  final bool animate;
  final Widget Function(double t) builder;

  @override
  Widget build(BuildContext context) {
    final still = !animate || MediaQuery.of(context).disableAnimations;
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: still ? 1 : 0, end: 1),
      duration: const Duration(milliseconds: 950),
      curve: Curves.easeOutCubic,
      builder: (context, t, _) => builder(t),
    );
  }
}

/// The figure for one ub:figure block, with the verdict drawn on it.
class FigureView extends StatelessWidget {
  const FigureView({
    super.key,
    required this.spec,
    required this.verdict,
    required this.large,
    required this.animate,
  });

  final JeffFigureSpec spec;
  final String? verdict;
  final bool large;
  final bool animate;

  @override
  Widget build(BuildContext context) {
    return FigureEntrance(
      animate: animate,
      builder: (t) => switch (spec) {
        JeffBudgetFigure s => _BudgetFigure(spec: s, verdict: verdict, large: large, t: t),
        JeffGoalFigure s => _GoalFigure(spec: s, verdict: verdict, large: large, t: t),
        JeffScheduleFigure s => _ScheduleFigure(spec: s, verdict: verdict, large: large, t: t),
        JeffChangeFigure s => _ChangeFigure(spec: s, verdict: verdict, large: large, t: t),
      },
    );
  }
}

// ---------------------------------------------------------------------------
// Shared pieces
// ---------------------------------------------------------------------------

/// Text that is white where it sits on a coloured fill and ink where it sits on
/// the bare track, so a verdict can run past the end of a short bar and stay
/// readable. [fillWidth] is measured from the left edge of this widget.
class _OnFill extends StatelessWidget {
  const _OnFill({required this.fillWidth, required this.builder});

  final double fillWidth;
  final Widget Function(Color color) builder;

  @override
  Widget build(BuildContext context) {
    return Stack(
      fit: StackFit.expand,
      children: [
        builder(FigureColors.ink),
        ClipRect(
          clipper: _LeftClip(fillWidth),
          child: builder(FigureColors.white),
        ),
      ],
    );
  }
}

class _LeftClip extends CustomClipper<Rect> {
  const _LeftClip(this.width);
  final double width;

  @override
  Rect getClip(Size size) =>
      Rect.fromLTWH(0, 0, width.clamp(0, size.width), size.height);

  @override
  bool shouldReclip(_LeftClip old) => old.width != width;
}

/// Diagonal stripes: the part of a bar that is over the line.
class _Hatch extends CustomPainter {
  const _Hatch({this.color = const Color(0x73FFFFFF), this.gap = 12, this.stroke = 5});

  final Color color;
  final double gap;
  final double stroke;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.clipRect(Offset.zero & size);
    final paint = Paint()
      ..color = color
      ..strokeWidth = stroke;
    for (var x = -size.height; x < size.width + size.height; x += gap) {
      canvas.drawLine(Offset(x, size.height), Offset(x + size.height, 0), paint);
    }
  }

  @override
  bool shouldRepaint(_Hatch old) => old.color != color;
}

/// A dashed rectangle outline, for the goal's target month.
class _DashedBox extends CustomPainter {
  const _DashedBox(this.color);
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = color
      ..strokeWidth = 3
      ..style = PaintingStyle.stroke;
    final path = Path()..addRect(Offset.zero & size);
    for (final metric in path.computeMetrics()) {
      for (var d = 0.0; d < metric.length; d += 12) {
        canvas.drawPath(metric.extractPath(d, d + 7), paint);
      }
    }
  }

  @override
  bool shouldRepaint(_DashedBox old) => old.color != color;
}

class _Swatch extends StatelessWidget {
  const _Swatch({required this.color, required this.label});

  final Color color;
  final String label;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 12,
          height: 12,
          color: color,
        ),
        const SizedBox(width: 8),
        Text(label, style: FigureType.text(14)),
      ],
    );
  }
}

/// Verdict on the left, a supporting figure on the right: the heading row of
/// the figures that do not carry the verdict inside a bar.
class _Heading extends StatelessWidget {
  const _Heading({required this.verdict, required this.large, required this.aside});

  final String? verdict;
  final bool large;
  final Widget aside;

  @override
  Widget build(BuildContext context) {
    return Wrap(
      alignment: WrapAlignment.spaceBetween,
      crossAxisAlignment: WrapCrossAlignment.end,
      spacing: 16,
      runSpacing: 8,
      children: [
        if (verdict != null) Text(verdict!, style: FigureType.display(large ? 36 : 26)),
        aside,
      ],
    );
  }
}

// ---------------------------------------------------------------------------
// Budget: "why am I over on X"
// ---------------------------------------------------------------------------

class _BudgetFigure extends StatelessWidget {
  const _BudgetFigure({
    required this.spec,
    required this.verdict,
    required this.large,
    required this.t,
  });

  final JeffBudgetFigure spec;
  final String? verdict;
  final bool large;
  final double t;

  @override
  Widget build(BuildContext context) {
    final total = spec.total;
    final over = total - spec.cap;
    final barH = large ? 150.0 : 96.0;
    const labelH = 28.0;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (spec.title != null) ...[
          Text(spec.title!, style: FigureType.text(14, color: FigureColors.muted)),
          const SizedBox(height: 6),
        ],
        LayoutBuilder(
          builder: (context, c) {
            final w = c.maxWidth;
            // Leave room past the end of the bar so an overspend reads as
            // spilling over the line rather than filling the box.
            final scale = math.max(total, spec.cap) / 0.88;
            double x(double v) => w * v / scale;
            final fill = x(total) * t;

            final parts = <Widget>[];
            var cursor = 0.0;
            for (final (i, item) in spec.items.indexed) {
              final left = x(cursor) * t;
              final width = x(item.value) * t;
              parts.add(Positioned(
                top: labelH,
                left: left,
                width: width,
                height: barH,
                child: ColoredBox(color: FigureColors.parts[i % FigureColors.parts.length]),
              ));
              cursor += item.value;
            }

            final lead = spec.items.first;
            final capX = x(spec.cap);

            return SizedBox(
              height: labelH + barH + 10,
              child: Stack(
                clipBehavior: Clip.none,
                children: [
                  Positioned(
                    top: labelH,
                    left: 0,
                    right: 0,
                    height: barH,
                    child: const ColoredBox(color: FigureColors.track),
                  ),
                  ...parts,
                  if (over > 0)
                    Positioned(
                      top: labelH,
                      left: capX,
                      width: math.max(0, fill - capX),
                      height: barH,
                      child: const CustomPaint(painter: _Hatch()),
                    ),
                  Positioned(
                    top: labelH,
                    left: 0,
                    right: 0,
                    height: barH,
                    child: _OnFill(
                      fillWidth: fill,
                      builder: (color) => Padding(
                        padding: EdgeInsets.symmetric(horizontal: large ? 26 : 18),
                        child: Column(
                          mainAxisAlignment: MainAxisAlignment.center,
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            if (verdict != null)
                              Text(
                                verdict!,
                                maxLines: 2,
                                overflow: TextOverflow.ellipsis,
                                style: FigureType.display(large ? 52 : 30, color: color),
                              ),
                            const SizedBox(height: 8),
                            Text(
                              '${lead.label}, ${money(lead.value)}',
                              style: FigureType.text(15, weight: FontWeight.w700, color: color),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                  if (over > 0 && t > 0.95 && fill - capX > 110)
                    Positioned(
                      top: labelH + barH - 32,
                      left: capX + 12,
                      child: Text(
                        '+${money(over)} over',
                        style: FigureType.text(17, weight: FontWeight.w800, color: FigureColors.white),
                      ),
                    ),
                  if (over <= 0 && t > 0.95)
                    Positioned(
                      top: labelH + barH - 32,
                      right: 16,
                      child: Text(
                        '${money(-over)} left',
                        style: FigureType.text(17, weight: FontWeight.w800),
                      ),
                    ),
                  // The budget line, standing proud of the bar.
                  Positioned(
                    top: labelH - 10,
                    left: capX - 2,
                    width: 4,
                    height: barH + 20,
                    child: const ColoredBox(color: FigureColors.ink),
                  ),
                  Positioned(
                    top: 0,
                    left: capX,
                    child: FractionalTranslation(
                      translation: const Offset(-0.5, 0),
                      child: Text(
                        '${money(spec.cap, whole: spec.cap % 1 == 0)} budget',
                        style: FigureType.text(13, weight: FontWeight.w700),
                      ),
                    ),
                  ),
                ],
              ),
            );
          },
        ),
        const SizedBox(height: 14),
        Wrap(
          spacing: 22,
          runSpacing: 8,
          children: [
            for (final (i, item) in spec.items.indexed)
              _Swatch(
                color: FigureColors.parts[i % FigureColors.parts.length],
                label: '${item.label}  ${money(item.value)}',
              ),
            if (over > 0)
              Text(
                '${money(total)} spent, ${money(over)} over',
                style: FigureType.text(14, weight: FontWeight.w700, color: FigureColors.overText),
              ),
          ],
        ),
      ],
    );
  }
}

// ---------------------------------------------------------------------------
// Goal: "when will I get there"
// ---------------------------------------------------------------------------

int _monthsBetween(DateTime a, DateTime b) => (b.year - a.year) * 12 + b.month - a.month;

class _GoalFigure extends StatelessWidget {
  const _GoalFigure({
    required this.spec,
    required this.verdict,
    required this.large,
    required this.t,
  });

  final JeffGoalFigure spec;
  final String? verdict;
  final bool large;
  final double t;

  @override
  Widget build(BuildContext context) {
    final eta = spec.eta;
    final deadline = spec.deadline;
    final etaIdx = eta == null ? null : _monthsBetween(spec.start, eta);
    final deadlineIdx = deadline == null ? null : _monthsBetween(spec.start, deadline);

    // Columns: every month from now through the later of the projection and
    // the target, with one spare when there is no target to close the row.
    var columns = 6;
    if (etaIdx != null) columns = math.max(columns, etaIdx + (deadlineIdx == null ? 2 : 1));
    if (deadlineIdx != null) columns = math.max(columns, deadlineIdx + 1);
    final labelEvery = columns <= 14 ? 1 : (columns <= 24 ? 2 : 3);
    final h = large ? 88.0 : 64.0;
    final progress = (spec.saved / spec.target).clamp(0.0, 1.0);

    return LayoutBuilder(
      builder: (context, c) {
        final w = c.maxWidth;
        final col = w / columns;
        final bandEnd = etaIdx != null ? col * (etaIdx + 1) : w * progress;
        final band = bandEnd * t;
        final late = deadlineIdx != null && etaIdx != null && deadlineIdx < etaIdx;

        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(
              height: h,
              child: Stack(
                clipBehavior: Clip.none,
                children: [
                  if (etaIdx == null)
                    const Positioned.fill(child: ColoredBox(color: FigureColors.track)),
                  Positioned(
                    left: 0,
                    top: 0,
                    bottom: 0,
                    width: band,
                    child: DecoratedBox(
                      decoration: BoxDecoration(
                        color: FigureColors.red,
                        borderRadius: BorderRadius.horizontal(left: Radius.circular(h / 2)),
                      ),
                    ),
                  ),
                  if (deadlineIdx != null && !late)
                    Positioned(
                      left: col * deadlineIdx + 4,
                      width: col - 4,
                      top: 0,
                      bottom: 0,
                      child: CustomPaint(
                        painter: const _DashedBox(FigureColors.blue),
                        child: Center(
                          child: Text(
                            'Target',
                            style: FigureType.text(14, weight: FontWeight.w700, color: FigureColors.blue),
                          ),
                        ),
                      ),
                    ),
                  if (late)
                    Positioned(
                      left: col * (deadlineIdx + 1) - 2,
                      width: 4,
                      top: -8,
                      bottom: -8,
                      child: const ColoredBox(color: FigureColors.blue),
                    ),
                  Positioned.fill(
                    child: _OnFill(
                      fillWidth: band,
                      builder: (color) => Padding(
                        padding: EdgeInsets.only(left: h * 0.3, right: 16),
                        child: Align(
                          alignment: Alignment.centerLeft,
                          child: Text(
                            verdict ?? spec.title ?? '',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: FigureType.display(large ? 32 : 24, color: color),
                          ),
                        ),
                      ),
                    ),
                  ),
                  if (t > 0.9)
                    Positioned(
                      left: band - 15,
                      top: h / 2 - 15,
                      child: Container(
                        width: 30,
                        height: 30,
                        decoration: BoxDecoration(
                          color: FigureColors.yellow,
                          shape: BoxShape.circle,
                          border: Border.all(color: FigureColors.ink, width: 3),
                        ),
                      ),
                    ),
                ],
              ),
            ),
            const SizedBox(height: 8),
            if (etaIdx != null || deadlineIdx != null)
              Row(
                children: [
                  for (var i = 0; i < columns; i++)
                    Expanded(
                      child: Text(
                        i % labelEvery == 0 || i == etaIdx || i == deadlineIdx
                            ? monthShort(DateTime(spec.start.year, spec.start.month + i))
                            : '',
                        style: FigureType.text(
                          13,
                          weight: i == etaIdx || i == deadlineIdx ? FontWeight.w700 : FontWeight.w400,
                          color: i == deadlineIdx ? FigureColors.blue : FigureColors.ink,
                        ),
                      ),
                    ),
                ],
              ),
            const SizedBox(height: 10),
            Text.rich(
              TextSpan(
                style: FigureType.text(15),
                children: [
                  TextSpan(
                    text: money(spec.saved, whole: spec.saved % 1 == 0),
                    style: FigureType.text(15, weight: FontWeight.w700),
                  ),
                  const TextSpan(text: ' of '),
                  TextSpan(
                    text: money(spec.target, whole: spec.target % 1 == 0),
                    style: FigureType.text(15, weight: FontWeight.w700),
                  ),
                  TextSpan(text: ' saved (${(spec.saved / spec.target * 100 + 1e-9).round()}%)'),
                  if (eta != null) TextSpan(text: '. On pace for ${monthYear(eta)}'),
                  if (deadline != null)
                    TextSpan(text: late ? ', after the ${monthYear(deadline)} target' : ', target ${monthYear(deadline)}'),
                  const TextSpan(text: '.'),
                ],
              ),
            ),
          ],
        );
      },
    );
  }
}

// ---------------------------------------------------------------------------
// Schedule: "what's coming out before payday"
// ---------------------------------------------------------------------------

class _ScheduleFigure extends StatelessWidget {
  const _ScheduleFigure({
    required this.spec,
    required this.verdict,
    required this.large,
    required this.t,
  });

  final JeffScheduleFigure spec;
  final String? verdict;
  final bool large;
  final double t;

  @override
  Widget build(BuildContext context) {
    final days = spec.end.difference(spec.start).inDays + 1;
    final byDay = <int, List<JeffScheduleItem>>{};
    for (final item in spec.items) {
      byDay.putIfAbsent(item.date.difference(spec.start).inDays, () => []).add(item);
    }
    final dayTotals = {for (final e in byDay.entries) e.key: e.value.fold<double>(0, (s, i) => s + i.value)};
    final maxDay = dayTotals.values.fold<double>(0, math.max);
    final areaH = large ? 150.0 : 104.0;
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final hasEnd = spec.endLabel != null && !byDay.containsKey(days - 1);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _Heading(
          verdict: verdict ?? spec.title,
          large: large,
          aside: Text.rich(
            TextSpan(
              style: FigureType.text(15),
              children: [
                TextSpan(text: money(spec.total), style: FigureType.text(15, weight: FontWeight.w700)),
                TextSpan(text: ' out across ${spec.items.length} ${spec.items.length == 1 ? 'bill' : 'bills'}'),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        LayoutBuilder(
          builder: (context, c) {
            final col = (c.maxWidth - (days - 1) * 6) / days;
            final roomy = col >= 64;
            return Column(
              children: [
                SizedBox(
                  height: areaH,
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.end,
                    children: [
                      for (var d = 0; d < days; d++) ...[
                        if (d > 0) const SizedBox(width: 6),
                        Expanded(
                          child: d == days - 1 && hasEnd
                              ? Container(
                                  height: areaH * t,
                                  color: FigureColors.yellow,
                                  alignment: Alignment.center,
                                  child: roomy && t > 0.9
                                      ? Text(spec.endLabel!, style: FigureType.text(15, weight: FontWeight.w700))
                                      : null,
                                )
                              : _DayColumn(
                                  items: byDay[d] ?? const [],
                                  isFirst: d == 0,
                                  maxDay: maxDay,
                                  areaH: areaH,
                                  roomy: roomy,
                                  t: t,
                                ),
                        ),
                      ],
                    ],
                  ),
                ),
                Container(height: 2, color: FigureColors.ink),
                const SizedBox(height: 6),
                Row(
                  children: [
                    for (var d = 0; d < days; d++) ...[
                      if (d > 0) const SizedBox(width: 6),
                      Expanded(
                        child: Builder(builder: (context) {
                          final date = DateTime(spec.start.year, spec.start.month, spec.start.day + d);
                          final edge = d == 0 || d == days - 1;
                          final label = roomy
                              ? '${weekdayDay(date)}${date == today ? ', today' : ''}'
                              : '${date.day}';
                          return Text(
                            label,
                            maxLines: 1,
                            overflow: TextOverflow.clip,
                            style: FigureType.text(13, weight: edge ? FontWeight.w700 : FontWeight.w400),
                          );
                        }),
                      ),
                    ],
                  ],
                ),
              ],
            );
          },
        ),
      ],
    );
  }
}

class _DayColumn extends StatelessWidget {
  const _DayColumn({
    required this.items,
    required this.isFirst,
    required this.maxDay,
    required this.areaH,
    required this.roomy,
    required this.t,
  });

  final List<JeffScheduleItem> items;
  final bool isFirst;
  final double maxDay;
  final double areaH;
  final bool roomy;
  final double t;

  @override
  Widget build(BuildContext context) {
    if (items.isEmpty) return const SizedBox.shrink();
    // Headroom for the label that sits above a block too short to hold it.
    final usable = areaH - 26;
    return Column(
      mainAxisAlignment: MainAxisAlignment.end,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final item in items) ...[
          Builder(builder: (context) {
            final h = maxDay <= 0 ? 0.0 : usable * item.value / maxDay * t;
            final fits = roomy && h >= 46;
            final fill = isFirst ? FigureColors.blue : null;
            final textColor = isFirst ? FigureColors.white : FigureColors.ink;
            final label = Text(
              roomy ? '${item.label} ${money(item.value)}' : money(item.value, whole: true),
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: FigureType.text(12, weight: FontWeight.w700),
            );
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (!fits && t > 0.9) ...[label, const SizedBox(height: 4)],
                Container(
                  height: math.max(h, h < 12 ? 10.0 * t : h),
                  padding: fits ? const EdgeInsets.fromLTRB(9, 6, 6, 6) : null,
                  decoration: BoxDecoration(
                    color: fill ?? (h < 12 ? FigureColors.ink : null),
                    border: fill == null && h >= 12
                        ? Border.all(color: FigureColors.ink, width: 2.5)
                        : null,
                  ),
                  child: fits && t > 0.9
                      ? Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          children: [
                            Text(item.label,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: FigureType.text(12, color: textColor)),
                            Text(money(item.value),
                                maxLines: 1,
                                style: FigureType.text(15, weight: FontWeight.w800, color: textColor)),
                          ],
                        )
                      : null,
                ),
              ],
            );
          }),
        ],
      ],
    );
  }
}

// ---------------------------------------------------------------------------
// Change: "did X go up"
// ---------------------------------------------------------------------------

class _ChangeFigure extends StatelessWidget {
  const _ChangeFigure({
    required this.spec,
    required this.verdict,
    required this.large,
    required this.t,
  });

  final JeffChangeFigure spec;
  final String? verdict;
  final bool large;
  final double t;

  @override
  Widget build(BuildContext context) {
    final before = spec.before.value;
    final after = spec.after.value;
    final diff = after - before;
    final top = math.max(before, after);
    final maxH = large ? 200.0 : 130.0;
    double h(double v) => top <= 0 ? 0 : maxH * v / top * t;
    final rise = diff > 0 ? h(diff) : 0.0;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _Heading(
          verdict: verdict ?? spec.title,
          large: large,
          aside: Column(
            crossAxisAlignment: CrossAxisAlignment.end,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text('${diff >= 0 ? '+' : '-'}${money(diff.abs())}',
                  style: FigureType.display(large ? 40 : 28, color: diff > 0 ? FigureColors.red : FigureColors.ink)),
              if (spec.note != null) ...[
                const SizedBox(height: 4),
                Text(spec.note!, style: FigureType.text(15)),
              ],
            ],
          ),
        ),
        const SizedBox(height: 18),
        ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 520),
          child: Column(
            children: [
              SizedBox(
                height: maxH + 40,
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Expanded(
                      child: _ChangeBar(
                        caption: money(before),
                        height: h(before),
                        child: DecoratedBox(
                          decoration: BoxDecoration(
                            border: Border(
                              top: BorderSide(color: FigureColors.ink, width: 3),
                              left: BorderSide(color: FigureColors.ink, width: 3),
                              right: BorderSide(color: FigureColors.ink, width: 3),
                            ),
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(width: 28),
                    Expanded(
                      child: _ChangeBar(
                        caption: money(after),
                        height: h(after),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            if (rise > 0)
                              SizedBox(
                                height: rise,
                                child: const ColoredBox(
                                  color: FigureColors.red,
                                  child: CustomPaint(
                                    size: Size.infinite,
                                    painter: _Hatch(color: FigureColors.white, gap: 9, stroke: 4),
                                  ),
                                ),
                              ),
                            const Expanded(child: ColoredBox(color: FigureColors.red)),
                          ],
                        ),
                      ),
                    ),
                  ],
                ),
              ),
              Container(height: 2, color: FigureColors.ink),
              const SizedBox(height: 6),
              Row(
                children: [
                  Expanded(child: Text(spec.before.label, textAlign: TextAlign.center, style: FigureType.text(14))),
                  const SizedBox(width: 28),
                  Expanded(
                    child: Text(
                      diff > 0 ? '${spec.after.label} (striped: the rise)' : spec.after.label,
                      textAlign: TextAlign.center,
                      style: FigureType.text(14),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _ChangeBar extends StatelessWidget {
  const _ChangeBar({required this.caption, required this.height, required this.child});

  final String caption;
  final double height;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Column(
      mainAxisAlignment: MainAxisAlignment.end,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(caption, textAlign: TextAlign.center, style: FigureType.text(15, weight: FontWeight.w700)),
        const SizedBox(height: 8),
        SizedBox(height: height, child: child),
      ],
    );
  }
}

// ---------------------------------------------------------------------------
// Jeff's generic visuals (ub:chart, ub:table), in the same language
// ---------------------------------------------------------------------------

String _chartValue(double v) => money(v, whole: v.abs() >= 1000);

class FigureChart extends StatelessWidget {
  const FigureChart({super.key, required this.spec, required this.animate});

  final JeffChartSpec spec;
  final bool animate;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (spec.title != null) ...[
          Text(spec.title!, style: FigureType.text(16, weight: FontWeight.w700)),
          const SizedBox(height: 12),
        ],
        FigureEntrance(
          animate: animate,
          builder: (t) => spec.isLine ? _Line(spec: spec, t: t) : _Bars(spec: spec, t: t),
        ),
      ],
    );
  }
}

class _Bars extends StatelessWidget {
  const _Bars({required this.spec, required this.t});

  final JeffChartSpec spec;
  final double t;

  @override
  Widget build(BuildContext context) {
    final top = spec.data.map((p) => p.value.abs()).fold<double>(0, math.max);
    final leader = spec.data.indexed.reduce((a, b) => b.$2.value > a.$2.value ? b : a).$1;
    return Column(
      children: [
        for (final (i, p) in spec.data.indexed)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Row(
              children: [
                SizedBox(
                  width: 150,
                  child: Text(p.label,
                      maxLines: 1, overflow: TextOverflow.ellipsis, style: FigureType.text(14)),
                ),
                Expanded(
                  child: Align(
                    alignment: Alignment.centerLeft,
                    child: FractionallySizedBox(
                      widthFactor: top <= 0 ? 0 : (p.value.abs() / top * t).clamp(0.0, 1.0),
                      child: Container(
                        height: 26,
                        color: i == leader ? FigureColors.red : FigureColors.ink,
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 12),
                SizedBox(
                  width: 96,
                  child: Text(_chartValue(p.value),
                      textAlign: TextAlign.right,
                      style: FigureType.text(14, weight: FontWeight.w700)),
                ),
              ],
            ),
          ),
      ],
    );
  }
}

class _Line extends StatelessWidget {
  const _Line({required this.spec, required this.t});

  final JeffChartSpec spec;
  final double t;

  @override
  Widget build(BuildContext context) {
    final values = spec.data.map((p) => p.value).toList();
    final hi = values.reduce(math.max);
    final lo = math.min(0.0, values.reduce(math.min));
    final every = (spec.data.length / 8).ceil();
    return Column(
      children: [
        SizedBox(
          height: 200,
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              SizedBox(
                width: 64,
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Text(_chartValue(hi), style: FigureType.text(12, color: FigureColors.muted)),
                    Text(_chartValue(lo), style: FigureType.text(12, color: FigureColors.muted)),
                  ],
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: CustomPaint(painter: _LinePainter(values: values, lo: lo, hi: hi, t: t)),
              ),
            ],
          ),
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            const SizedBox(width: 74),
            for (final (i, p) in spec.data.indexed)
              Expanded(
                child: Text(i % every == 0 ? p.label : '',
                    maxLines: 1,
                    overflow: TextOverflow.clip,
                    style: FigureType.text(12, color: FigureColors.muted)),
              ),
          ],
        ),
      ],
    );
  }
}

class _LinePainter extends CustomPainter {
  const _LinePainter({required this.values, required this.lo, required this.hi, required this.t});

  final List<double> values;
  final double lo;
  final double hi;
  final double t;

  @override
  void paint(Canvas canvas, Size size) {
    final grid = Paint()
      ..color = FigureColors.rule
      ..strokeWidth = 1.5;
    for (final f in [0.0, 0.5]) {
      canvas.drawLine(Offset(0, size.height * f + 1), Offset(size.width, size.height * f + 1), grid);
    }
    canvas.drawLine(
      Offset(0, size.height),
      Offset(size.width, size.height),
      Paint()
        ..color = FigureColors.ink
        ..strokeWidth = 2,
    );
    if (values.isEmpty) return;
    final span = hi - lo == 0 ? 1 : hi - lo;
    final step = values.length == 1 ? 0.0 : size.width / (values.length - 1);
    final points = [
      for (final (i, v) in values.indexed)
        Offset(i * step, size.height - (v - lo) / span * (size.height - 8) - 4),
    ];
    final path = Path()..moveTo(points.first.dx, points.first.dy);
    for (final p in points.skip(1)) {
      path.lineTo(p.dx, p.dy);
    }
    final metric = path.computeMetrics().firstOrNull;
    final drawn = metric == null ? path : metric.extractPath(0, metric.length * t);
    canvas.drawPath(
      drawn,
      Paint()
        ..color = FigureColors.red
        ..strokeWidth = 5
        ..strokeCap = StrokeCap.round
        ..strokeJoin = StrokeJoin.round
        ..style = PaintingStyle.stroke,
    );
    if (t > 0.95) {
      for (final p in points) {
        canvas.drawCircle(p, 6, Paint()..color = FigureColors.red);
      }
    }
  }

  @override
  bool shouldRepaint(_LinePainter old) => old.t != t || old.values != values;
}

class FigureTable extends StatelessWidget {
  const FigureTable({super.key, required this.spec});

  final JeffTableSpec spec;

  @override
  Widget build(BuildContext context) {
    final width = spec.columns.length;
    TableRow row(List<String> cells, {bool header = false}) => TableRow(
          decoration: BoxDecoration(
            border: Border(
              bottom: BorderSide(
                color: header ? FigureColors.ink : FigureColors.rule,
                width: header ? 2 : 1.5,
              ),
            ),
          ),
          children: [
            for (var i = 0; i < width; i++)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 10),
                child: Text(
                  i < cells.length ? cells[i] : '',
                  textAlign: i == 0 ? TextAlign.left : TextAlign.right,
                  style: FigureType.text(
                    header ? 13 : 15,
                    weight: header || i == 0 ? FontWeight.w700 : FontWeight.w400,
                    color: header ? FigureColors.muted : FigureColors.ink,
                  ),
                ),
              ),
          ],
        );

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (spec.title != null) ...[
          Text(spec.title!, style: FigureType.text(16, weight: FontWeight.w700)),
          const SizedBox(height: 6),
        ],
        Table(
          columnWidths: const {0: FlexColumnWidth(2)},
          children: [
            row(spec.columns, header: true),
            for (final r in spec.rows) row(r),
          ],
        ),
      ],
    );
  }
}
