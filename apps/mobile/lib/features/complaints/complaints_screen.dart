import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import '../../shared/status_chip.dart';
import 'complaints_controller.dart';
import 'models/complaint.dart';

/// "Report a problem" — the reporter's side of complaint handling.
///
/// Lists what has been filed and what an administrator has said back. The state
/// on each card is the backend's; this screen never closes a complaint.
class ComplaintsScreen extends StatefulWidget {
  const ComplaintsScreen({this.rideId, this.rideSummary, super.key});

  /// Pre-attach a ride, when opened from that ride's details.
  final String? rideId;
  final String? rideSummary;

  @override
  State<ComplaintsScreen> createState() => _ComplaintsScreenState();
}

class _ComplaintsScreenState extends State<ComplaintsScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) context.read<ComplaintsController>().refresh();
    });
  }

  Future<void> _refresh() => context.read<ComplaintsController>().refresh();

  Future<void> _openForm() async {
    await Navigator.of(context).push(
      MaterialPageRoute(
        builder: (_) => RaiseComplaintScreen(
          rideId: widget.rideId,
          rideSummary: widget.rideSummary,
        ),
      ),
    );
    if (mounted) await _refresh();
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<ComplaintsController>();

    return Scaffold(
      appBar: AppBar(title: const Text('Complaints')),
      floatingActionButton: FloatingActionButton.extended(
        key: const Key('new-complaint-button'),
        onPressed: _openForm,
        icon: const Icon(Icons.add),
        label: const Text('Report a problem'),
      ),
      body: RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 96),
          children: [
            if (controller.error != null) ...[
              ErrorPanel(message: controller.error!, onRetry: _refresh),
              const SizedBox(height: 16),
            ],
            if (controller.items.isEmpty)
              const EmptyState(
                icon: Icons.support_agent_outlined,
                title: 'Nothing reported',
                description:
                    'If something goes wrong on a ride, report it here and an '
                    'administrator will look into it.',
              )
            else
              for (final complaint in controller.items)
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: _ComplaintCard(complaint: complaint),
                ),
            const SizedBox(height: 16),
            Text(
              'An administrator reviews each report and replies here. Pull down '
              'to check for a response.',
              textAlign: TextAlign.center,
              style: Theme.of(context).textTheme.bodySmall?.copyWith(
                    color: Theme.of(context).colorScheme.outline,
                  ),
            ),
          ],
        ),
      ),
    );
  }
}

class _ComplaintCard extends StatelessWidget {
  const _ComplaintCard({required this.complaint});

  final Complaint complaint;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                ComplaintStateChip(
                  state: complaint.state,
                  label: complaint.stateLabel,
                ),
                const Spacer(),
                Text(
                  friendlyDateTime(complaint.createdAt),
                  style: theme.textTheme.bodySmall
                      ?.copyWith(color: scheme.outline),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Text(
              complaint.subject,
              style: theme.textTheme.titleSmall
                  ?.copyWith(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 4),
            Text(complaint.description, style: theme.textTheme.bodyMedium),
            if (complaint.rideSummary != null) ...[
              const SizedBox(height: 8),
              Row(
                children: [
                  Icon(Icons.route_outlined, size: 14, color: scheme.outline),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      complaint.rideSummary!,
                      style: theme.textTheme.bodySmall
                          ?.copyWith(color: scheme.outline),
                    ),
                  ),
                ],
              ),
            ],
            if (complaint.hasResponse) ...[
              const SizedBox(height: 12),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: scheme.secondaryContainer,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Response from STCL',
                      style: theme.textTheme.labelMedium?.copyWith(
                        color: scheme.onSecondaryContainer,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      complaint.adminResponse,
                      style: theme.textTheme.bodyMedium
                          ?.copyWith(color: scheme.onSecondaryContainer),
                    ),
                    if (complaint.handledByName != null) ...[
                      const SizedBox(height: 4),
                      Text(
                        '— ${complaint.handledByName}',
                        style: theme.textTheme.bodySmall
                            ?.copyWith(color: scheme.onSecondaryContainer),
                      ),
                    ],
                  ],
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// The form that files a complaint.
class RaiseComplaintScreen extends StatefulWidget {
  const RaiseComplaintScreen({this.rideId, this.rideSummary, super.key});

  final String? rideId;
  final String? rideSummary;

  @override
  State<RaiseComplaintScreen> createState() => _RaiseComplaintScreenState();
}

class _RaiseComplaintScreenState extends State<RaiseComplaintScreen> {
  final _formKey = GlobalKey<FormState>();
  final _subject = TextEditingController();
  final _description = TextEditingController();

  @override
  void dispose() {
    _subject.dispose();
    _description.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;
    final controller = context.read<ComplaintsController>();
    final ok = await controller.raise(
      subject: _subject.text.trim(),
      description: _description.text.trim(),
      rideId: widget.rideId,
    );
    if (!mounted) return;
    if (ok) {
      Navigator.of(context).pop();
      showSnack(context, 'Reported. An administrator will review it.');
    } else {
      showSnack(context, controller.error ?? 'Could not file your report.');
    }
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<ComplaintsController>();
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(title: const Text('Report a problem')),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(16),
        child: Form(
          key: _formKey,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (widget.rideSummary != null) ...[
                Container(
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: theme.colorScheme.surfaceContainerHighest,
                    borderRadius: BorderRadius.circular(10),
                  ),
                  child: Row(
                    children: [
                      Icon(Icons.route_outlined,
                          size: 16, color: theme.colorScheme.outline),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          'About: ${widget.rideSummary}',
                          style: theme.textTheme.bodySmall,
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 16),
              ],
              TextFormField(
                key: const Key('complaint-subject-field'),
                controller: _subject,
                maxLength: 150,
                decoration: const InputDecoration(
                  labelText: 'What went wrong?',
                  border: OutlineInputBorder(),
                  hintText: 'Driver took a long detour',
                ),
                validator: (value) => (value == null || value.trim().isEmpty)
                    ? 'Give your report a short title'
                    : null,
              ),
              const SizedBox(height: 8),
              TextFormField(
                key: const Key('complaint-description-field'),
                controller: _description,
                minLines: 4,
                maxLines: 8,
                maxLength: 4000,
                decoration: const InputDecoration(
                  labelText: 'Tell us what happened',
                  border: OutlineInputBorder(),
                  alignLabelWithHint: true,
                ),
                validator: (value) => (value == null || value.trim().isEmpty)
                    ? 'Describe what happened'
                    : null,
              ),
              const SizedBox(height: 8),
              FilledButton(
                key: const Key('submit-complaint-button'),
                onPressed: controller.busy ? null : _submit,
                child: Text(controller.busy ? 'Sending…' : 'Submit report'),
              ),
              const SizedBox(height: 10),
              Text(
                'Reporting a problem does not change the ride it is about — a '
                'completed ride stays completed. An administrator will reply in '
                'your complaints list.',
                style: theme.textTheme.bodySmall
                    ?.copyWith(color: theme.colorScheme.outline),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
