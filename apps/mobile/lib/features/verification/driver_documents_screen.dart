import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import '../../shared/status_chip.dart';
import 'models/driver_profile.dart';
import 'verification_controller.dart';

/// Where a driver hands their documents to an administrator.
///
/// The screen is honest about two things:
///
/// * what has actually been submitted — a declared licence number is shown as a
///   number, not as a document on file
/// * who decides — the driver submits, an administrator approves, and until then
///   going online is refused by the backend rather than hidden by this app
class DriverDocumentsScreen extends StatefulWidget {
  const DriverDocumentsScreen({super.key});

  @override
  State<DriverDocumentsScreen> createState() => _DriverDocumentsScreenState();
}

class _DriverDocumentsScreenState extends State<DriverDocumentsScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) context.read<VerificationController>().refresh();
    });
  }

  Future<void> _refresh() => context.read<VerificationController>().refresh();

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<VerificationController>();
    final profile = controller.profile;

    return Scaffold(
      appBar: AppBar(title: const Text('Verification')),
      body: RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
          children: [
            if (controller.error != null) ...[
              ErrorPanel(message: controller.error!, onRetry: _refresh),
              const SizedBox(height: 16),
            ],
            if (profile == null)
              const Padding(
                padding: EdgeInsets.symmetric(vertical: 40),
                child: Center(child: CircularProgressIndicator()),
              )
            else ...[
              _StatusCard(profile: profile),
              const SizedBox(height: 20),
              Text('Documents',
                  style: Theme.of(context).textTheme.titleMedium),
              const SizedBox(height: 8),
              for (final document in profile.documents)
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: _DocumentTile(document: document),
                ),
              const SizedBox(height: 20),
              _DocumentForm(profile: profile),
              const SizedBox(height: 20),
              _VehicleSection(profile: profile),
              const SizedBox(height: 24),
              Text(
                'Attaching a photograph of a document needs a device file '
                'picker, which this prototype phase does not include. The API '
                'accepts uploads, and the administrator sees exactly which '
                'documents have a scan and which are a declared number only.',
                style: Theme.of(context).textTheme.bodySmall?.copyWith(
                      color: Theme.of(context).colorScheme.outline,
                    ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// The verification state, and what happens next.
class _StatusCard extends StatelessWidget {
  const _StatusCard({required this.profile});

  final DriverProfile profile;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final background = profile.isVerified
        ? scheme.primaryContainer
        : profile.isRejected
            ? scheme.errorContainer
            : scheme.surfaceContainerHighest;

    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              VerificationChip(
                key: const Key('verification-chip'),
                state: profile.verificationState,
                label: profile.verificationStateLabel,
              ),
              const Spacer(),
              if (profile.documentsSubmittedAt != null)
                Text(
                  'Submitted ${friendlyDateTime(profile.documentsSubmittedAt!)}',
                  style: theme.textTheme.bodySmall,
                ),
            ],
          ),
          const SizedBox(height: 12),
          Text(profile.statusSummary, style: theme.textTheme.bodyMedium),
          if (profile.verifiedByName != null) ...[
            const SizedBox(height: 6),
            Text(
              'Approved by ${profile.verifiedByName}',
              style: theme.textTheme.bodySmall,
            ),
          ],
        ],
      ),
    );
  }
}

class _DocumentTile extends StatelessWidget {
  const _DocumentTile({required this.document});

  final ReviewableDocument document;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final provided = document.hasReference || document.hasFile;

    return Card(
      margin: EdgeInsets.zero,
      child: ListTile(
        leading: Icon(
          provided ? Icons.check_circle_outline : Icons.radio_button_unchecked,
          color: provided ? theme.colorScheme.primary : theme.colorScheme.outline,
        ),
        title: Text(document.label),
        subtitle: Text(
          document.hasReference ? document.reference : 'Not provided yet',
          style: theme.textTheme.bodySmall,
        ),
        trailing: Text(
          document.status,
          style: theme.textTheme.bodySmall
              ?.copyWith(color: theme.colorScheme.outline),
        ),
      ),
    );
  }
}

/// Licence and ID numbers, submitted for review.
class _DocumentForm extends StatefulWidget {
  const _DocumentForm({required this.profile});

  final DriverProfile profile;

  @override
  State<_DocumentForm> createState() => _DocumentFormState();
}

class _DocumentFormState extends State<_DocumentForm> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _licence;
  late final TextEditingController _identity;

  @override
  void initState() {
    super.initState();
    _licence = TextEditingController(text: widget.profile.licenceNumber);
    _identity = TextEditingController(text: widget.profile.identityNumber);
  }

  @override
  void dispose() {
    _licence.dispose();
    _identity.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;
    final controller = context.read<VerificationController>();
    final ok = await controller.submit(
      licenceNumber: _licence.text.trim(),
      identityNumber: _identity.text.trim(),
    );
    if (!mounted) return;
    showSnack(
      context,
      ok
          ? 'Documents submitted. An administrator will review them.'
          : controller.error ?? 'Could not submit your documents.',
    );
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<VerificationController>();
    final verified = widget.profile.isVerified;

    if (verified) {
      return Text(
        'Your documents are verified. Contact an administrator if any of them '
        'need to change.',
        style: Theme.of(context).textTheme.bodySmall?.copyWith(
              color: Theme.of(context).colorScheme.outline,
            ),
      );
    }

    return Form(
      key: _formKey,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            widget.profile.hasSubmittedDocuments
                ? 'Resubmit your details'
                : 'Submit your details',
            style: Theme.of(context).textTheme.titleMedium,
          ),
          const SizedBox(height: 10),
          TextFormField(
            key: const Key('licence-number-field'),
            controller: _licence,
            decoration: const InputDecoration(
              labelText: 'Driving licence number',
              border: OutlineInputBorder(),
            ),
            validator: (value) => (value == null || value.trim().isEmpty)
                ? 'Enter your licence number'
                : null,
          ),
          const SizedBox(height: 12),
          TextFormField(
            key: const Key('identity-number-field'),
            controller: _identity,
            decoration: const InputDecoration(
              labelText: 'Government ID number',
              border: OutlineInputBorder(),
              helperText: 'Aadhaar, PAN or another photo ID',
            ),
            validator: (value) => (value == null || value.trim().isEmpty)
                ? 'Enter an ID number'
                : null,
          ),
          const SizedBox(height: 14),
          FilledButton(
            key: const Key('submit-documents-button'),
            onPressed: controller.busy ? null : _submit,
            child: Text(
              controller.busy
                  ? 'Submitting…'
                  : widget.profile.hasSubmittedDocuments
                      ? 'Resubmit for review'
                      : 'Submit for review',
            ),
          ),
          const SizedBox(height: 6),
          Text(
            'Submitting puts you offline until an administrator has reviewed '
            'your documents.',
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: Theme.of(context).colorScheme.outline,
                ),
          ),
        ],
      ),
    );
  }
}

/// The vehicle whose RC is reviewed alongside the driver's own documents.
class _VehicleSection extends StatefulWidget {
  const _VehicleSection({required this.profile});

  final DriverProfile profile;

  @override
  State<_VehicleSection> createState() => _VehicleSectionState();
}

class _VehicleSectionState extends State<_VehicleSection> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _registration;
  late final TextEditingController _make;
  late final TextEditingController _model;
  late final TextEditingController _colour;
  bool _editing = false;

  @override
  void initState() {
    super.initState();
    final vehicle = widget.profile.vehicle;
    _registration = TextEditingController(text: vehicle?.registrationNumber);
    _make = TextEditingController(text: vehicle?.make);
    _model = TextEditingController(text: vehicle?.model);
    _colour = TextEditingController(text: vehicle?.colour);
    _editing = vehicle == null;
  }

  @override
  void dispose() {
    _registration.dispose();
    _make.dispose();
    _model.dispose();
    _colour.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_formKey.currentState!.validate()) return;
    final controller = context.read<VerificationController>();
    final ok = await controller.registerVehicle(
      registrationNumber: _registration.text.trim(),
      make: _make.text.trim(),
      model: _model.text.trim(),
      colour: _colour.text.trim(),
    );
    if (!mounted) return;
    if (ok) setState(() => _editing = false);
    showSnack(
      context,
      ok
          ? 'Vehicle saved. Its RC is reviewed with your documents.'
          : controller.error ?? 'Could not save your vehicle.',
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final controller = context.watch<VerificationController>();
    final vehicle = widget.profile.vehicle;

    if (!_editing && vehicle != null) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Vehicle', style: theme.textTheme.titleMedium),
          const SizedBox(height: 8),
          Card(
            margin: EdgeInsets.zero,
            child: ListTile(
              title: Text(vehicle.registrationNumber),
              subtitle: Text(
                '${vehicle.description} · ${vehicle.seatCapacity} seats'
                '${vehicle.colour.isEmpty ? '' : ' · ${vehicle.colour}'}',
              ),
              trailing: VerificationChip(state: vehicle.verificationState),
            ),
          ),
          const SizedBox(height: 8),
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton(
              onPressed: () => setState(() => _editing = true),
              child: const Text('Change vehicle'),
            ),
          ),
        ],
      );
    }

    return Form(
      key: _formKey,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('Vehicle', style: theme.textTheme.titleMedium),
          const SizedBox(height: 10),
          TextFormField(
            key: const Key('vehicle-registration-field'),
            controller: _registration,
            textCapitalization: TextCapitalization.characters,
            decoration: const InputDecoration(
              labelText: 'Registration number',
              border: OutlineInputBorder(),
              helperText: 'As printed on the RC, e.g. RJ14-CA-2026',
            ),
            validator: (value) => (value == null || value.trim().isEmpty)
                ? 'Enter the registration number'
                : null,
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: TextFormField(
                  controller: _make,
                  decoration: const InputDecoration(
                    labelText: 'Make',
                    border: OutlineInputBorder(),
                  ),
                  validator: (value) => (value == null || value.trim().isEmpty)
                      ? 'Required'
                      : null,
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: TextFormField(
                  controller: _model,
                  decoration: const InputDecoration(
                    labelText: 'Model',
                    border: OutlineInputBorder(),
                  ),
                  validator: (value) => (value == null || value.trim().isEmpty)
                      ? 'Required'
                      : null,
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          TextFormField(
            controller: _colour,
            decoration: const InputDecoration(
              labelText: 'Colour (optional)',
              border: OutlineInputBorder(),
            ),
          ),
          const SizedBox(height: 14),
          FilledButton(
            key: const Key('save-vehicle-button'),
            onPressed: controller.busy ? null : _save,
            child: Text(controller.busy ? 'Saving…' : 'Save vehicle'),
          ),
          if (vehicle != null) ...[
            const SizedBox(height: 6),
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton(
                onPressed: () => setState(() => _editing = false),
                child: const Text('Cancel'),
              ),
            ),
          ],
        ],
      ),
    );
  }
}
