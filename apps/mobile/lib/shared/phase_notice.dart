import 'package:flutter/material.dart';

/// Shared scaffold body used by each role's Phase 0 placeholder screen.
class PhaseNotice extends StatelessWidget {
  const PhaseNotice({
    required this.title,
    required this.description,
    required this.plannedFeatures,
    super.key,
  });

  final String title;
  final String description;
  final List<String> plannedFeatures;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return SingleChildScrollView(
      padding: const EdgeInsets.all(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('$title experience', style: theme.textTheme.headlineSmall),
          const SizedBox(height: 8),
          Text(description, style: theme.textTheme.bodyMedium),
          const SizedBox(height: 24),
          Text('Planned for later phases', style: theme.textTheme.titleSmall),
          const SizedBox(height: 8),
          for (final feature in plannedFeatures)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 3),
              child: Row(
                children: [
                  const Icon(Icons.circle, size: 6),
                  const SizedBox(width: 10),
                  Expanded(child: Text(feature)),
                ],
              ),
            ),
        ],
      ),
    );
  }
}
