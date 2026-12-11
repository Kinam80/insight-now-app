import 'package:flutter/material.dart';

import '../theme/app_theme.dart';

/// 잠긴 일일 브리핑 카드.
///
/// 제목·미리보기(30초 요약 맛보기)·포인트 가격만 보여 주고,
/// 버튼 한 번으로 서버에서 포인트 차감 열람을 요청합니다.
class BriefingLockCard extends StatelessWidget {
  static const Color gold = AppColors.amber;
  static const Color mint = AppColors.teal;

  final String title;
  final String teaser;
  final String message;
  final int pointCost;
  final bool isUnlocking;
  final String? errorMessage;
  final VoidCallback? onUnlock;

  const BriefingLockCard({
    super.key,
    required this.title,
    required this.pointCost,
    this.teaser = '',
    this.message = '',
    this.isUnlocking = false,
    this.errorMessage,
    this.onUnlock,
  });

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            const Icon(Icons.lock_outline_rounded, color: gold, size: 20),
            const SizedBox(width: 8),
            Text(
              pointCost > 0 ? '리워드 포인트 브리핑' : '잠긴 콘텐츠',
              style: const TextStyle(
                color: gold,
                fontSize: 12,
                fontWeight: FontWeight.w800,
                letterSpacing: 0.4,
              ),
            ),
          ],
        ),
        const SizedBox(height: 14),
        Text(
          title,
          style: const TextStyle(
            color: AppColors.ink,
            fontSize: 21,
            height: 1.35,
            fontWeight: FontWeight.bold,
          ),
        ),
        const SizedBox(height: 16),
        if (teaser.trim().isNotEmpty)
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: AppColors.surface,
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: gold.withValues(alpha: 0.22)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  '미리보기 · 30초 요약',
                  style: TextStyle(
                    color: mint,
                    fontSize: 11,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  teaser,
                  style: const TextStyle(
                    color: AppColors.ink2,
                    fontSize: 14,
                    height: 1.55,
                  ),
                ),
              ],
            ),
          ),
        if (message.isNotEmpty) ...[
          const SizedBox(height: 18),
          Text(
            message,
            style: const TextStyle(color: AppColors.ink2, fontSize: 13),
          ),
        ],
        const SizedBox(height: 20),
        if (onUnlock != null)
          SizedBox(
            width: double.infinity,
            height: 52,
            child: FilledButton.icon(
              key: const Key('briefing-unlock-button'),
              onPressed: isUnlocking ? null : onUnlock,
              style: FilledButton.styleFrom(
                backgroundColor: AppColors.primary,
                foregroundColor: Colors.white,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(14),
                ),
              ),
              icon: isUnlocking
                  ? const SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(
                        strokeWidth: 2,
                        color: Colors.white,
                      ),
                    )
                  : const Icon(Icons.bolt_rounded, size: 20),
              label: Text(
                isUnlocking
                    ? '포인트로 여는 중…'
                    : (pointCost > 0 ? '${pointCost}P로 지금 열기' : '포인트로 지금 열기'),
                style: const TextStyle(
                  fontSize: 15,
                  fontWeight: FontWeight.w800,
                ),
              ),
            ),
          ),
        if (onUnlock != null) ...[
          const SizedBox(height: 10),
          const Text(
            '한 번 연 브리핑은 다시 볼 때 포인트가 차감되지 않습니다.',
            style: TextStyle(color: AppColors.ink3, fontSize: 11),
          ),
        ],
        if (errorMessage != null) ...[
          const SizedBox(height: 14),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: Colors.redAccent.withValues(alpha: 0.12),
              borderRadius: BorderRadius.circular(12),
              border: Border.all(
                color: Colors.redAccent.withValues(alpha: 0.35),
              ),
            ),
            child: Text(
              errorMessage!,
              style: const TextStyle(color: AppColors.danger, fontSize: 12),
            ),
          ),
        ],
      ],
    );
  }
}
