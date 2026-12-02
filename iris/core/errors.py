# Copyright (C) 2026 IrisOpenVideoLib contributors; SPDX-License-Identifier: Apache-2.0
"""Errors shared by every driver.

RecordingError: the camera refused or the reply was not one of the measured shapes;
nothing is retried. RetryableRecordingError: the operation did not reach the camera or
the camera said to try again later; the caller may retry.
"""


class RecordingError(RuntimeError):
    pass


class RetryableRecordingError(RecordingError):
    pass
