"""Domain errors raised by the planning services and mapped to HTTP responses by the API."""


class PlannerError(Exception):
    """Base class for expected, user-facing planning failures."""


class InvalidLocation(PlannerError):
    """The location text could not be understood or found."""


class OutsideServiceArea(PlannerError):
    """The location is valid but not in the contiguous United States."""


class RoutingUnavailable(PlannerError):
    """The external routing/geocoding service failed or returned an unusable answer."""


class InvalidParameter(PlannerError):
    """A request parameter other than a location is out of range."""
