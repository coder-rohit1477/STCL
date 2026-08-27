/// A driver's verification status, as the backend reports it.
///
/// This is the model behind the screen that answers "why can I not go online?"
/// — so it carries the rejection reason and which documents are actually on
/// file, not just a state name.
class DriverProfile {
  const DriverProfile({
    required this.id,
    required this.fullName,
    required this.phone,
    required this.licenceNumber,
    required this.identityNumber,
    required this.verificationState,
    required this.verificationStateLabel,
    required this.isVerified,
    required this.isOnline,
    required this.canAcceptRides,
    required this.hasSubmittedDocuments,
    required this.documents,
    required this.vehicle,
    required this.rejectionReason,
    required this.documentsSubmittedAt,
    required this.verifiedAt,
    required this.verifiedByName,
  });

  factory DriverProfile.fromJson(Map<String, dynamic> json) => DriverProfile(
        id: json['id'] as String,
        fullName: json['full_name'] as String,
        phone: json['phone'] as String,
        licenceNumber: json['licence_number'] as String? ?? '',
        identityNumber: json['identity_number'] as String? ?? '',
        verificationState: json['verification_state'] as String,
        verificationStateLabel: json['verification_state_label'] as String,
        isVerified: json['is_verified'] as bool,
        isOnline: json['is_online'] as bool,
        canAcceptRides: json['can_accept_rides'] as bool,
        hasSubmittedDocuments: json['has_submitted_documents'] as bool,
        documents: (json['documents'] as List<dynamic>? ?? const [])
            .cast<Map<String, dynamic>>()
            .map(ReviewableDocument.fromJson)
            .toList(),
        vehicle: json['vehicle'] == null
            ? null
            : DriverVehicle.fromJson(json['vehicle'] as Map<String, dynamic>),
        rejectionReason: json['rejection_reason'] as String? ?? '',
        documentsSubmittedAt: _date(json['documents_submitted_at']),
        verifiedAt: _date(json['verified_at']),
        verifiedByName: json['verified_by_name'] as String?,
      );

  final String id;
  final String fullName;
  final String phone;
  final String licenceNumber;
  final String identityNumber;
  final String verificationState;
  final String verificationStateLabel;
  final bool isVerified;
  final bool isOnline;
  final bool canAcceptRides;
  final bool hasSubmittedDocuments;
  final List<ReviewableDocument> documents;
  final DriverVehicle? vehicle;
  final String rejectionReason;
  final DateTime? documentsSubmittedAt;
  final DateTime? verifiedAt;
  final String? verifiedByName;

  bool get isPending => verificationState == 'PENDING';
  bool get isRejected => verificationState == 'REJECTED';

  /// True when the ball is in the administrator's court.
  bool get isAwaitingReview => isPending && hasSubmittedDocuments;

  /// True when the driver still has something to hand in.
  bool get needsSubmission => isRejected || !hasSubmittedDocuments;

  /// One line for the dashboard, saying what happens next.
  String get statusSummary {
    if (isVerified) {
      return isOnline
          ? 'Verified — you are receiving ride requests.'
          : 'Verified — go online to receive requests.';
    }
    if (isRejected) {
      return rejectionReason.isEmpty
          ? 'Your documents were not approved. Please resubmit.'
          : 'Not approved: $rejectionReason';
    }
    if (hasSubmittedDocuments) {
      return 'Your documents are with an administrator. You will be able to '
          'go online once they are approved.';
    }
    return 'Submit your documents so an administrator can verify you.';
  }
}

/// One document an administrator reviews.
///
/// [hasFile] is reported honestly: a declared reference number with no scan
/// attached is shown as exactly that, rather than as a document on file.
class ReviewableDocument {
  const ReviewableDocument({
    required this.kind,
    required this.label,
    required this.reference,
    required this.hasReference,
    required this.hasFile,
    required this.fileUrl,
  });

  factory ReviewableDocument.fromJson(Map<String, dynamic> json) =>
      ReviewableDocument(
        kind: json['kind'] as String,
        label: json['label'] as String,
        reference: json['reference'] as String? ?? '',
        hasReference: json['has_reference'] as bool,
        hasFile: json['has_file'] as bool,
        fileUrl: json['file_url'] as String?,
      );

  final String kind;
  final String label;
  final String reference;
  final bool hasReference;
  final bool hasFile;
  final String? fileUrl;

  String get status {
    if (hasFile) return 'Scan attached';
    if (hasReference) return 'Number given, no scan';
    return 'Not provided';
  }
}

/// The driver's active vehicle. Its RC is reviewed with the driver's documents.
class DriverVehicle {
  const DriverVehicle({
    required this.registrationNumber,
    required this.make,
    required this.model,
    required this.colour,
    required this.seatCapacity,
    required this.verificationState,
  });

  factory DriverVehicle.fromJson(Map<String, dynamic> json) => DriverVehicle(
        registrationNumber: json['registration_number'] as String,
        make: json['make'] as String? ?? '',
        model: json['model'] as String? ?? '',
        colour: json['colour'] as String? ?? '',
        seatCapacity: json['seat_capacity'] as int? ?? 4,
        verificationState: json['verification_state'] as String,
      );

  final String registrationNumber;
  final String make;
  final String model;
  final String colour;
  final int seatCapacity;
  final String verificationState;

  String get description => [
        if (make.isNotEmpty) make,
        if (model.isNotEmpty) model,
      ].join(' ');
}

DateTime? _date(Object? value) =>
    value == null ? null : DateTime.tryParse(value as String)?.toLocal();
