from django.core.cache import cache


class FinanceReportCache:
    """
    A class to manage caching of finance reports.
    """

    TIMEOUT = 300
    PREFIX = "finance:daily_report:"

    @classmethod
    def make_key(cls, report_date):
        """
        Create a cache key for the given report date.
        """
        return f"{cls.PREFIX}{report_date.isoformat()}"

    @classmethod
    def get(cls, report_date):
        """
        Retrieve a cached report for the given date.
        """
        key = cls.make_key(report_date)
        return cache.get(key)

    @classmethod
    def set(cls, report_date, data):
        """
        Cache a report for the given date.
        """
        key = cls.make_key(report_date)
        cache.set(key, data, timeout=cls.TIMEOUT)

    @classmethod
    def invalidate(cls, report_date):
        """
        Invalidate the cached report for the given date.
        """
        key = cls.make_key(report_date)
        cache.delete(key)
