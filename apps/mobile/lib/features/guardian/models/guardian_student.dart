/// A student one guardian is authorised to follow, with what they may see.
///
/// The permissions are the **student's** to set; this is a read-only view of
/// what they granted.
class GuardianStudent {
  const GuardianStudent({
    required this.linkId,
    required this.studentId,
    required this.fullName,
    required this.universityId,
    required this.canViewLiveLocation,
    required this.receivesRideNotifications,
    required this.receivesSosAlerts,
    this.relationship = '',
  });

  factory GuardianStudent.fromJson(Map<String, dynamic> json) =>
      GuardianStudent(
        linkId: json['id'] as String,
        studentId: json['student_id'] as String,
        fullName: json['full_name'] as String,
        universityId: json['university_id'] as String? ?? '',
        canViewLiveLocation: json['can_view_live_location'] as bool? ?? false,
        receivesRideNotifications:
            json['receives_ride_notifications'] as bool? ?? false,
        receivesSosAlerts: json['receives_sos_alerts'] as bool? ?? false,
        relationship: json['relationship'] as String? ?? '',
      );

  final String linkId;
  final String studentId;
  final String fullName;
  final String universityId;
  final bool canViewLiveLocation;
  final bool receivesRideNotifications;
  final bool receivesSosAlerts;
  final String relationship;

  String get firstName => fullName.split(' ').first;
}

/// A guardian link as the *student* sees it, on their own account.
class GuardianLink {
  const GuardianLink({
    required this.id,
    required this.fullName,
    required this.phone,
    required this.canViewLiveLocation,
    required this.receivesRideNotifications,
    required this.receivesSosAlerts,
    required this.isAuthorised,
    this.relationship = '',
  });

  factory GuardianLink.fromJson(Map<String, dynamic> json) => GuardianLink(
        id: json['id'] as String,
        fullName: json['full_name'] as String,
        phone: json['phone'] as String,
        canViewLiveLocation: json['can_view_live_location'] as bool? ?? false,
        receivesRideNotifications:
            json['receives_ride_notifications'] as bool? ?? false,
        receivesSosAlerts: json['receives_sos_alerts'] as bool? ?? false,
        isAuthorised: json['is_authorised'] as bool? ?? false,
        relationship: json['relationship'] as String? ?? '',
      );

  final String id;
  final String fullName;
  final String phone;
  final bool canViewLiveLocation;
  final bool receivesRideNotifications;
  final bool receivesSosAlerts;
  final bool isAuthorised;
  final String relationship;
}
