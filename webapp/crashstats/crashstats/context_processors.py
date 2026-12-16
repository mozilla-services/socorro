# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

from django.conf import settings as django_settings


DATASET_SESSION_KEY = "quick_nav_dataset"

# This dictionary maps option names from the dataset drop-down to the corresponding
# values of the `submission_type` parameter.
DATASET_FILTERS = {"reports": "!ping", "pings": "ping", "all": "all"}


def settings(request):
    return {"settings": django_settings}


def quick_nav_dataset(request):
    dataset = None
    submission_type = ""
    if django_settings.SHOW_DATASET_SELECTOR:
        # Error pages can be rendered before session middleware has run.
        session = getattr(request, "session", {})
        dataset = session.get(DATASET_SESSION_KEY)
        if dataset in DATASET_FILTERS:
            submission_type = DATASET_FILTERS[dataset]
        else:
            # Select the server default without adding an explicit URL filter.
            default = (
                django_settings.SUPERSEARCH_DEFAULT_SUBMISSION_TYPE_FILTER or "all"
            )
            dataset = next(
                (name for name, value in DATASET_FILTERS.items() if value == default),
                None,
            )

    return {
        "quick_nav_dataset": dataset,
        "quick_nav_submission_type": submission_type,
        "quick_nav_dataset_filters": DATASET_FILTERS,
    }
