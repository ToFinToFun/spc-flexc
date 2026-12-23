"""Actions with secrets from the SPC panel: a websocket command, not a
service call (Home Assistant records service calls with their data)."""

import inspect
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.exceptions import ServiceValidationError

from custom_components.spc_flexc import services


def _connection():
    connection = MagicMock()
    connection.context.return_value = None
    return connection


async def _run(hass, msg):
    connection = _connection()
    # Undo the decorators: the admin check is HA's; the handler is ours.
    handler = inspect.unwrap(services._ws_private_action)
    await handler(hass, connection, msg)
    return connection


@pytest.mark.asyncio
async def test_private_action_runs_the_service_handler_without_a_service_call() -> None:
    handler = AsyncMock()
    hass = MagicMock()
    hass.data = {
        services._PRIVATE_ACTIONS: {"set_pin": (handler, services.SET_PIN_SCHEMA)}
    }
    connection = await _run(
        hass,
        {"id": 1, "service": "set_pin", "service_data": {"user_id": 96, "pin": "1234"}},
    )
    call = handler.await_args.args[0]
    assert call.service == "set_pin" and call.data["pin"] == "1234"
    hass.services.async_call.assert_not_called()
    connection.send_result.assert_called_once_with(1)


@pytest.mark.asyncio
async def test_private_action_errors_never_contain_the_secret() -> None:
    hass = MagicMock()
    handler = AsyncMock(side_effect=ServiceValidationError("PIN refused"))
    hass.data = {
        services._PRIVATE_ACTIONS: {"set_pin": (handler, services.SET_PIN_SCHEMA)}
    }
    bad = await _run(
        hass,
        {"id": 2, "service": "set_pin", "service_data": {"user_id": 96, "pin": "12a4"}},
    )
    assert "12a4" not in str(bad.send_error.call_args)
    handler.assert_not_awaited()
    refused = await _run(
        hass,
        {"id": 3, "service": "set_pin", "service_data": {"user_id": 96, "pin": "1234"}},
    )
    assert refused.send_error.call_args.args[2] == "PIN refused"


def test_only_actions_with_secrets_take_this_path() -> None:
    assert set(services.PRIVATE_SERVICES) == {
        "set_pin",
        "enable_pin_management",
        "add_user",
        "edit_user",
        "engineer_login",
    }
