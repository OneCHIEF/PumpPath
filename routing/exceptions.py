"""Structured domain exceptions and DRF exception handler for PumpPath."""

import logging
from typing import Any

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)


class PumpPathError(Exception):
    """Base domain exception producing a structured API error response."""

    code = 'PUMPPATH_ERROR'
    http_status = status.HTTP_400_BAD_REQUEST

    def __init__(self, message: str, details: Any = None, code: str | None = None, http_status: int | None = None):
        super().__init__(message)
        self.message = message
        self.details = details
        if code is not None:
            self.code = code
        if http_status is not None:
            self.http_status = http_status


class LocationNotFoundError(PumpPathError):
    code = 'LOCATION_NOT_FOUND'
    http_status = status.HTTP_400_BAD_REQUEST


class LocationOutsideUSAError(PumpPathError):
    code = 'LOCATION_OUTSIDE_USA'
    http_status = status.HTTP_400_BAD_REQUEST


class RoutingServiceError(PumpPathError):
    code = 'ROUTING_SERVICE_UNAVAILABLE'
    http_status = status.HTTP_502_BAD_GATEWAY


class NoRouteFoundError(PumpPathError):
    code = 'NO_ROUTE_FOUND'
    http_status = status.HTTP_422_UNPROCESSABLE_ENTITY


class InfeasibleFuelRouteError(PumpPathError):
    code = 'INFEASIBLE_FUEL_ROUTE'
    http_status = status.HTTP_422_UNPROCESSABLE_ENTITY


def pumppath_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    """Format both PumpPathError and DRF exceptions into a uniform error envelope."""
    if isinstance(exc, PumpPathError):
        payload: dict[str, Any] = {
            'error': {
                'code': exc.code,
                'message': exc.message,
            }
        }
        if exc.details is not None:
            payload['error']['details'] = exc.details
        return Response(payload, status=exc.http_status)

    response = exception_handler(exc, context)
    if response is not None:
        detail = response.data
        message = 'Request validation failed.'
        if isinstance(detail, dict) and 'detail' in detail:
            message = str(detail['detail'])
        response.data = {
            'error': {
                'code': f'HTTP_{response.status_code}',
                'message': message,
                'details': detail,
            }
        }
        return response

    logger.exception('Unhandled exception in PumpPath API', exc_info=exc)
    return Response(
        {
            'error': {
                'code': 'INTERNAL_SERVER_ERROR',
                'message': 'An unexpected internal error occurred.',
            }
        },
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
