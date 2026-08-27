import '../../core/api/api_client.dart';
import 'models/complaint.dart';

/// Complaint calls, from the reporter's side.
///
/// There is no method here that changes a complaint's state: working a complaint
/// through to a resolution is the administrator's job, and the app only files
/// one and reads the answer.
class ComplaintsRepository {
  ComplaintsRepository(this._client);

  final ApiClient _client;

  /// My complaints, newest first.
  Future<List<Complaint>> myComplaints() async {
    final rows = await _client.getList('/complaints/');
    return rows.map(Complaint.fromJson).toList();
  }

  /// File a complaint, optionally about a ride I was party to.
  Future<Complaint> raise({
    required String subject,
    required String description,
    String? rideId,
  }) async =>
      Complaint.fromJson(await _client.post('/complaints/', {
        'subject': subject,
        'description': description,
        if (rideId != null) 'ride_id': rideId,
      }));
}
