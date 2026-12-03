import 'package:flutter/material.dart';
import 'package:flutter/physics.dart';

import '../services/haptics.dart';

class TapScale extends StatefulWidget {
  const TapScale({
    super.key,
    required this.child,
    this.onTap,
    this.scaleDown = 0.96,
  });

  final Widget child;
  final VoidCallback? onTap;
  final double scaleDown;

  @override
  State<TapScale> createState() => _TapScaleState();
}

class _TapScaleState extends State<TapScale>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller;
  late Animation<double> _scaleAnimation;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController.unbounded(vsync: this);
    _scaleAnimation = _controller.drive(
      Tween<double>(begin: 1.0, end: 1.0),
    );
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _onTapDown(TapDownDetails _) {
    // Feel + sight fire together on touch-down. Disabled targets stay silent.
    if (widget.onTap != null) Haptics.press();
    _scaleAnimation = _controller.drive(
      Tween<double>(begin: _scaleAnimation.value, end: widget.scaleDown),
    );
    _controller.value = 0.0;
    _controller.animateTo(
      1.0,
      duration: const Duration(milliseconds: 100),
      curve: Curves.easeOut,
    );
  }

  void _onTapUp(TapUpDetails _) {
    _springBack();
  }

  void _onTapCancel() {
    _springBack();
  }

  void _springBack() {
    _scaleAnimation = _controller.drive(
      Tween<double>(begin: _scaleAnimation.value, end: 1.0),
    );
    final simulation = SpringSimulation(
      const SpringDescription(mass: 1.0, stiffness: 400.0, damping: 15.0),
      0.0, // start
      1.0, // end
      0.0, // initial velocity
    );
    _controller.animateWith(simulation);
  }

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTapDown: _onTapDown,
      onTapUp: _onTapUp,
      onTapCancel: _onTapCancel,
      onTap: widget.onTap,
      behavior: HitTestBehavior.opaque,
      child: AnimatedBuilder(
        animation: _scaleAnimation,
        builder: (context, child) {
          return Transform.scale(
            scale: _scaleAnimation.value,
            child: child,
          );
        },
        child: widget.child,
      ),
    );
  }
}
