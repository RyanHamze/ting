"""Config and options flow for Ting: sign in once, store the tokens."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
    ConfigEntry,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)

from .auth.cognito import CognitoClient, CognitoError
from .const import (
    CONF_API_KEY,
    CONF_PASSWORD,
    CONF_REFRESH_TOKEN,
    CONF_USER_ID,
    CONF_USERNAME,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_VOLTAGE_PUBLISH_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MAX_VOLTAGE_PUBLISH_INTERVAL,
    MIN_SCAN_INTERVAL,
    MIN_VOLTAGE_PUBLISH_INTERVAL,
)

log = logging.getLogger(__name__)

STEP_USER = vol.Schema({
    vol.Required(CONF_USERNAME): str,
    vol.Required(CONF_PASSWORD): str,
})


class TingConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._reauth_entry: ConfigEntry | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            session = async_get_clientsession(self.hass)
            try:
                identity = await CognitoClient(session).sign_in(
                    username, user_input[CONF_PASSWORD])
            except CognitoError as err:
                errors["base"] = _error_key(err)
                log.debug("sign-in failed in config flow: %s", err.code)
            else:
                await self.async_set_unique_id(identity.user_id)
                data = {
                    CONF_USERNAME: username,
                    CONF_PASSWORD: user_input[CONF_PASSWORD],
                    CONF_USER_ID: identity.user_id,
                    CONF_API_KEY: identity.api_key,
                    CONF_REFRESH_TOKEN: identity.refresh_token,
                }
                if self._reauth_entry is not None:
                    self._abort_if_unique_id_mismatch(reason="wrong_account")
                    return self.async_update_reload_and_abort(
                        self._reauth_entry, data=data)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=f"Ting ({username})", data=data)

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER, errors=errors)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        self._reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"])
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is None:
            username = self._reauth_entry.data.get(CONF_USERNAME, "") if self._reauth_entry else ""
            return self.async_show_form(
                step_id="reauth_confirm",
                data_schema=vol.Schema({
                    vol.Required(CONF_USERNAME, default=username): str,
                    vol.Required(CONF_PASSWORD): str,
                }),
            )
        return await self.async_step_user(user_input)

    @staticmethod
    @callback
    def async_get_options_flow(entry: ConfigEntry) -> OptionsFlow:
        return TingOptionsFlow()


def _error_key(err: CognitoError) -> str:
    if err.code in ("NotAuthorizedException", "UserNotFoundException", "account"):
        return "invalid_auth"
    if not err.hold:
        return "cannot_connect"
    return "unknown"


class TingOptionsFlow(OptionsFlow):
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        schema = vol.Schema({
            vol.Optional(
                "scan_interval",
                default=options.get("scan_interval", DEFAULT_SCAN_INTERVAL),
            ): NumberSelector(NumberSelectorConfig(
                min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL, step=5,
                unit_of_measurement="s", mode=NumberSelectorMode.BOX)),
            vol.Optional(
                "voltage_publish_interval",
                default=options.get("voltage_publish_interval", DEFAULT_VOLTAGE_PUBLISH_INTERVAL),
            ): NumberSelector(NumberSelectorConfig(
                min=MIN_VOLTAGE_PUBLISH_INTERVAL, max=MAX_VOLTAGE_PUBLISH_INTERVAL, step=1,
                unit_of_measurement="s", mode=NumberSelectorMode.BOX)),
        })
        return self.async_show_form(step_id="init", data_schema=schema)
