# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

import copy

from django.conf import settings

from crashstats import libproduct
from crashstats.crashstats import models

from crashstats.supersearch.libsupersearch import (
    SuperSearchStatusModel,
    get_allowed_fields,
    get_supersearch_fields,
    sanitize_params,
)

from socorro import settings as socorro_settings
from socorro.lib import BadArgumentError
from socorro.libclass import build_instance_from_settings

SUPERSEARCH_META_PARAMS = (
    ("_aggs.product.version", list),
    ("_aggs.android_cpu_abi.android_manufacturer.android_model", list),
    ("_columns", list),
    ("_facets", list),
    ("_facets_size", int),
    "_fields",
    ("_results_offset", int),
    ("_results_number", int),
    "_return_query",
    ("_sort", list),
)


# Those parameters contain list of fields and thus need to be verified before
# sent to the middleware, so that no private field can be accessed.
PARAMETERS_LISTING_FIELDS = (
    "_aggs.product.version",
    "_aggs.android_cpu_abi.android_manufacturer.android_model",
    "_facets",
    "_sort",
)


def get_api_allowlist(include_all_fields=False):
    """Returns an API_ALLOWLIST value based on SUPERSEARCH_FIELDS"""

    all_fields = get_supersearch_fields()
    fields = []
    for meta in all_fields.values():
        if (
            meta["name"] not in fields
            and meta["is_returned"]
            and (include_all_fields or not meta["webapp_permissions_needed"])
        ):
            fields.append(meta["name"])

    return {"hits": fields}


class ESSocorroMiddleware(models.SocorroMiddleware):
    post = None
    put = None
    delete = None


def validate_products(product_value):
    """Validates product values against supported products.

    :param product_value: str or list of str denoting products

    :raises BadArgumentError: if there are invalid products specified

    """
    if not product_value:
        return

    if isinstance(product_value, str):
        product_value = [product_value]

    # Do some data validation here before we go further to reduce efforts
    valid_products = {product.name for product in libproduct.get_products()}
    invalid_products = set(product_value) - valid_products
    if invalid_products:
        invalid_products_str = ", ".join(invalid_products)
        raise BadArgumentError(f"Not valid products: {invalid_products_str}")


class SuperSearch(ESSocorroMiddleware):
    IS_PUBLIC = True

    HELP_TEXT = """
    API for searching and faceting on crash reports.
    """

    API_ALLOWLIST = get_api_allowlist()

    @property
    def defaults(self):
        return {"submission_type": settings.SUPERSEARCH_DEFAULT_SUBMISSION_TYPE_FILTER}

    def parse_parameters(self, kwargs):
        # A standalone "all" explicitly bypasses the configured filter.
        if kwargs.get("submission_type") in ("all", ["all"]):
            kwargs["submission_type"] = models.FILTER_ANY
        return super().parse_parameters(kwargs)

    def __init__(self):
        self.all_fields = get_supersearch_fields()

        # These fields contain lists of other fields. Later on, we want to
        # make sure that none of those listed fields are restricted.
        self.parameters_listing_fields = list(PARAMETERS_LISTING_FIELDS)

        self.extended_fields = self._get_extended_params()
        for field in self.extended_fields:
            if "_histogram." in field[0] or "_aggs." in field[0]:
                self.parameters_listing_fields.append(field[0])

        self.possible_params = (
            tuple(
                (x["name"], list) for x in self.all_fields.values() if x["is_exposed"]
            )
            + SUPERSEARCH_META_PARAMS
            + tuple(self.extended_fields)
        )

    def get_implementation(self):
        es_crash_dest = build_instance_from_settings(socorro_settings.ES_STORAGE)
        return es_crash_dest.build_supersearch()

    def _get_extended_params(self):
        # Add aggregation fields to all fields, and add histogram fields for all
        # 'date','integer', or 'float' fields.
        extended_fields = []
        for field in self.all_fields.values():
            if not field["is_exposed"]:
                continue

            extended_fields.append(("_aggs.%s" % field["name"], list))

            interval_types = {
                "date": str,
                "integer": int,
                "float": float,
            }

            if field["query_type"] in interval_types:
                extended_fields.append(("_histogram.%s" % field["name"], list))

                # Intervals can be strings for dates (like "day" or "1.5h"), but
                # integers and floats are integers and floats.
                interval_type = interval_types[field["query_type"]]

                extended_fields.append(
                    ("_histogram_interval.%s" % field["name"], interval_type)
                )

        return tuple(extended_fields)

    def get(self, dont_cache=False, refresh_cache=False, **kwargs):
        # Sanitize all parameters based on the user's permissions.
        # We sanitize kwargs via an allowlist of SuperSearch fields and
        # meta fields. Without separating out dont_cache and refresh_cache,
        # these would get removed from kwargs, which would regress crash_verify.

        allowed_fields = set(get_allowed_fields(self.api_user))

        # Extend that list with the special fields, like `_histogram.*`.
        # Those are accepted values for fields listing other fields.
        for field in self.extended_fields:
            histogram = field[0]
            if not histogram.startswith("_histogram."):
                continue

            field_name = histogram[len("_histogram.") :]
            if (
                field_name in self.all_fields
                and self.all_fields[field_name]["is_returned"]
                and field_name in allowed_fields
            ):
                allowed_fields.add(histogram)

        for field in set(allowed_fields):
            allowed_fields.add("_cardinality.%s" % field)

        # Strip every param referencing a field the caller isn't allowed to see:
        # filters, aggregation/histogram param names, and list-of-fields values.
        kwargs = sanitize_params(
            kwargs,
            allowed_fields,
            list_of_fields_params=self.parameters_listing_fields,
        )

        # SuperSearch requires that the list of fields be passed to it.
        kwargs["_fields"] = self.all_fields

        # Do some data validation here before we go further to reduce efforts
        validate_products(kwargs.get("product"))

        return super().get(dont_cache=dont_cache, refresh_cache=refresh_cache, **kwargs)


class SuperSearchUnredacted(SuperSearch):
    IS_PUBLIC = True

    HELP_TEXT = """
    API for searching and faceting on crash reports. Requires permissions depending on
    which fields are being queried.
    """

    API_ALLOWLIST = get_api_allowlist(include_all_fields=True)

    def __init__(self):
        self.all_fields = get_supersearch_fields()

        histogram_fields = self._get_extended_params()

        self.possible_params = (
            tuple(
                (x["name"], list) for x in self.all_fields.values() if x["is_exposed"]
            )
            + SUPERSEARCH_META_PARAMS
            + histogram_fields
        )

        permissions = {}
        for field_data in self.all_fields.values():
            for perm in field_data["webapp_permissions_needed"]:
                permissions[perm] = True

        self.API_REQUIRED_PERMISSIONS = tuple(permissions.keys())

    def get_implementation(self):
        es_crash_dest = build_instance_from_settings(socorro_settings.ES_STORAGE)
        return es_crash_dest.build_supersearch()

    def get(self, **kwargs):
        # SuperSearch requires that the list of fields be passed to it.
        kwargs["_fields"] = self.all_fields

        # Do some data validation here before we go further to reduce efforts
        validate_products(kwargs.get("product"))

        # Notice that here we use `SuperSearch` as the class, so that we
        # shortcut the `get` function in that class. The goal is to avoid
        # the _facets field cleaning.
        return super(SuperSearch, self).get(**kwargs)


class SuperSearchFields(ESSocorroMiddleware):
    _es_crash_dest = build_instance_from_settings(socorro_settings.ES_STORAGE)
    _fields = get_supersearch_fields()

    IS_PUBLIC = True

    HELP_TEXT = """
    API for getting the list of super search fields.
    """

    API_ALLOWLIST = None

    def get(self, **kwargs):
        return copy.deepcopy(self._fields)

    def get_by_source_key(self, key):
        for field in self.get().values():
            if self._es_crash_dest.get_source_key(field) == key:
                return field


class SuperSearchStatus(ESSocorroMiddleware):
    cache_seconds = 0

    def get_implementation(self):
        return SuperSearchStatusModel()


class Query(ESSocorroMiddleware):
    # No API_ALLOWLIST because this can't be accessed through the public API.

    required_params = ("query",)

    possible_params = ("indices",)

    def get_implementation(self):
        es_crash_dest = build_instance_from_settings(socorro_settings.ES_STORAGE)
        return es_crash_dest.build_query()
