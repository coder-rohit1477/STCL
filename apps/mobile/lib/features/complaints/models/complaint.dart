/// A complaint, as its author reads it.
///
/// The same shape the admin panel reads: there is nothing on a complaint an
/// administrator may see that its author may not, including who answered them.
class Complaint {
  const Complaint({
    required this.id,
    required this.reference,
    required this.subject,
    required this.description,
    required this.state,
    required this.stateLabel,
    required this.isOpen,
    required this.raisedByName,
    required this.rideId,
    required this.rideSummary,
    required this.adminResponse,
    required this.handledByName,
    required this.resolvedAt,
    required this.createdAt,
  });

  factory Complaint.fromJson(Map<String, dynamic> json) => Complaint(
        id: json['id'] as String,
        reference: json['reference'] as String? ?? '',
        subject: json['subject'] as String,
        description: json['description'] as String,
        state: json['state'] as String,
        stateLabel: json['state_label'] as String,
        isOpen: json['is_open'] as bool,
        raisedByName: json['raised_by_name'] as String? ?? '',
        rideId: json['ride_id'] as String?,
        rideSummary: json['ride_summary'] as String?,
        adminResponse: json['admin_response'] as String? ?? '',
        handledByName: json['handled_by_name'] as String?,
        resolvedAt: _date(json['resolved_at']),
        createdAt: _date(json['created_at']) ?? DateTime.now(),
      );

  final String id;
  final String reference;
  final String subject;
  final String description;
  final String state;
  final String stateLabel;
  final bool isOpen;
  final String raisedByName;
  final String? rideId;
  final String? rideSummary;
  final String adminResponse;
  final String? handledByName;
  final DateTime? resolvedAt;
  final DateTime createdAt;

  bool get hasResponse => adminResponse.isNotEmpty;
  bool get isAboutARide => rideId != null;
}

DateTime? _date(Object? value) =>
    value == null ? null : DateTime.tryParse(value as String)?.toLocal();
