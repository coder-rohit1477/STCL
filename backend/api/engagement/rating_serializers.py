"""What a student may send when rating a ride, and what comes back.

Both shapes are plain `Serializer`s with named fields — no `ModelSerializer`,
no `exclude`. A column added to `Rating` later cannot become visible, or
writable, because somebody forgot to exclude it.

The write shape carries **no target**. Who is being rated is resolved from
`ride.driver.user` in the service, so a client cannot aim a rating at a driver
who never drove them. The read shape carries no `rated_by` or `rated_user`
either: the first would identify a rater to a driver, and the second is implied
by the ride.
"""

from __future__ import annotations

from rest_framework import serializers

CATEGORY_HELP = "Optional, 1-5. Omit to leave this aspect unrated."


class RatingSubmitSerializer(serializers.Serializer):
    """A student's rating of the driver who completed their ride.

    `score` is the overall verdict and the only required field — it is what
    drives the driver's average and their standing. The four categories break
    that verdict down and are each optional: a rater who has nothing to say
    about punctuality leaves it out, and the omission is stored as null rather
    than as a zero that would drag an average down for feedback nobody gave.

    The categories are not averaged into `score`, and `score` is not distributed
    across them. A student may rate five overall and three for punctuality;
    both are recorded exactly as given.
    """

    score = serializers.IntegerField(min_value=1, max_value=5)
    punctuality = serializers.IntegerField(
        min_value=1, max_value=5, required=False, allow_null=True, help_text=CATEGORY_HELP
    )
    behaviour = serializers.IntegerField(
        min_value=1, max_value=5, required=False, allow_null=True, help_text=CATEGORY_HELP
    )
    safety = serializers.IntegerField(
        min_value=1, max_value=5, required=False, allow_null=True, help_text=CATEGORY_HELP
    )
    driving_quality = serializers.IntegerField(
        min_value=1, max_value=5, required=False, allow_null=True, help_text=CATEGORY_HELP
    )
    comment = serializers.CharField(required=False, allow_blank=True, max_length=2000, default="")


class StudentRatingSubmitSerializer(serializers.Serializer):
    """A driver's rating of the student they carried.

    Only the aspects a passenger is answerable for. `safety` and
    `driving_quality` are not fields here, and DRF drops unknown keys, so a
    client that sends them cannot store them on a student.
    """

    score = serializers.IntegerField(min_value=1, max_value=5)
    punctuality = serializers.IntegerField(
        min_value=1,
        max_value=5,
        required=False,
        allow_null=True,
        help_text="Optional, 1-5: ready at the pickup on time. " + CATEGORY_HELP,
    )
    behaviour = serializers.IntegerField(
        min_value=1, max_value=5, required=False, allow_null=True, help_text=CATEGORY_HELP
    )
    comment = serializers.CharField(required=False, allow_blank=True, max_length=2000, default="")


class RatingSerializer(serializers.Serializer):
    """A rating as the student who wrote it reads it back."""

    id = serializers.UUIDField(source="public_id", read_only=True)
    score = serializers.IntegerField(read_only=True)
    punctuality = serializers.IntegerField(read_only=True, allow_null=True)
    behaviour = serializers.IntegerField(read_only=True, allow_null=True)
    safety = serializers.IntegerField(read_only=True, allow_null=True)
    driving_quality = serializers.IntegerField(read_only=True, allow_null=True)
    comment = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
