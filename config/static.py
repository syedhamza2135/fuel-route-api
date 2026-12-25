from django.contrib.staticfiles.storage import ManifestStaticFilesStorage


class HashedFiles(ManifestStaticFilesStorage):
    """Every name has a hash of the file in it, so that browsers can keep the file for good."""

    support_js_module_import_aggregation = True  # also where one script imports another
