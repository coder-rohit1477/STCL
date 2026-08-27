import '../rides/ride_controllers.dart';
import 'models/complaint.dart';
import 'complaints_repository.dart';

/// The reporter's complaint list.
///
/// An administrator's response arrives by re-reading the backend — the same way
/// the app learns that a driver accepted a ride. Nothing is resolved locally.
class ComplaintsController extends LoadingController {
  ComplaintsController(this._repository);

  final ComplaintsRepository _repository;

  List<Complaint> _items = const [];

  List<Complaint> get items => _items;
  List<Complaint> get open => _items.where((item) => item.isOpen).toList();
  List<Complaint> get closed => _items.where((item) => !item.isOpen).toList();
  bool get hasOpen => open.isNotEmpty;

  Future<bool> refresh() => guard(() async {
        _items = await _repository.myComplaints();
      });

  /// File a complaint and put it at the top of the list.
  Future<bool> raise({
    required String subject,
    required String description,
    String? rideId,
  }) =>
      guard(() async {
        final filed = await _repository.raise(
          subject: subject,
          description: description,
          rideId: rideId,
        );
        _items = [filed, ..._items];
      });
}
