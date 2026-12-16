import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.agents.stp_execution_agent.agent.llm import AzureClient, GroqClient, create_llm
from app.llm.provider import (
    LLMConfigError,
    build_chat_model,
    build_provider_client,
    get_provider,
    resolve_api_key,
    resolve_model,
)


class SharedLLMProviderTests(unittest.TestCase):
    def test_provider_aliases_are_normalized(self):
        with patch.dict(os.environ, {"API_PROVIDER": "azure_openai"}, clear=True):
            self.assertEqual(get_provider(), "azure")

    def test_gemini_is_the_only_supported_google_provider_name(self):
        with patch.dict(os.environ, {"API_PROVIDER": "gemini"}, clear=True):
            self.assertEqual(get_provider(), "gemini")
        with patch.dict(os.environ, {"API_PROVIDER": "google"}, clear=True):
            with self.assertRaisesRegex(LLMConfigError, "Unsupported LLM provider"):
                resolve_api_key()

    def test_code_analysis_uses_its_dedicated_key(self):
        with patch.dict(
            os.environ,
            {
                "API_PROVIDER": "gemini",
                "CODE_ANALYSIS_API_KEY": "analysis-key",
                "GEMINI_API_KEY": "shared-key",
            },
            clear=True,
        ):
            self.assertEqual(
                resolve_api_key(credential_scope="code_analysis"), "analysis-key"
            )
            self.assertEqual(resolve_api_key(), "shared-key")

    def test_code_analysis_does_not_fall_back_to_shared_key(self):
        with patch.dict(
            os.environ,
            {"API_PROVIDER": "gemini", "GEMINI_API_KEY": "shared-key"},
            clear=True,
        ):
            with self.assertRaisesRegex(LLMConfigError, "does not fall back"):
                resolve_api_key(credential_scope="code_analysis")

    def test_model_override_precedes_global_and_provider_model(self):
        with patch.dict(
            os.environ,
            {
                "API_PROVIDER": "gemini",
                "LLM_MODEL": "global-model",
                "GEMINI_MODEL": "gemini-model",
            },
            clear=True,
        ):
            self.assertEqual(resolve_model(), "global-model")
            self.assertEqual(resolve_model(model_override="retry-model"), "retry-model")

    def test_global_model_applies_to_selected_provider_only(self):
        with patch.dict(
            os.environ,
            {
                "API_PROVIDER": "openai",
                "LLM_MODEL": "shared-openai-model",
                "OPENAI_MODEL": "provider-openai-model",
                "GEMINI_MODEL": "shared-gemini-model",
            },
            clear=True,
        ):
            self.assertEqual(resolve_model("openai"), "shared-openai-model")
            self.assertEqual(resolve_model("gemini"), "shared-gemini-model")

    def test_global_model_overrides_azure_deployment(self):
        with patch.dict(
            os.environ,
            {
                "API_PROVIDER": "azure",
                "LLM_MODEL": "shared-deployment",
                "AZURE_OPENAI_DEPLOYMENT": "configured-deployment",
            },
            clear=True,
        ):
            self.assertEqual(resolve_model("azure"), "shared-deployment")

    def test_factory_passes_the_code_analysis_key_to_gemini_client(self):
        gemini_model = Mock(return_value=object())
        with patch.dict(
            os.environ,
            {
                "API_PROVIDER": "gemini",
                "CODE_ANALYSIS_API_KEY": "analysis-key",
                "GEMINI_API_KEY": "shared-key",
                "GEMINI_MODEL": "gemini-test",
            },
            clear=True,
        ), patch(
            "app.llm.provider.importlib.import_module",
            return_value=SimpleNamespace(ChatGoogleGenerativeAI=gemini_model),
        ):
            result = build_chat_model(credential_scope="code_analysis")

        self.assertIsNotNone(result)
        gemini_model.assert_called_once_with(
            model="gemini-test",
            temperature=0.1,
            google_api_key="analysis-key",
        )

    def test_chat_model_factory_uses_shared_key_by_default(self):
        openai_model = Mock(return_value=object())
        with patch.dict(
            os.environ,
            {
                "API_PROVIDER": "openai",
                "OPENAI_API_KEY": "shared-key",
                "CODE_ANALYSIS_API_KEY": "analysis-key",
            },
            clear=True,
        ), patch(
            "app.llm.provider.importlib.import_module",
            return_value=SimpleNamespace(ChatOpenAI=openai_model),
        ):
            build_chat_model()

        openai_model.assert_called_once_with(
            model="gpt-4o-mini",
            temperature=0.1,
            api_key="shared-key",
        )

    def test_factory_rejects_missing_azure_endpoint_or_deployment(self):
        with patch.dict(
            os.environ,
            {
                "API_PROVIDER": "azure",
                "AZURE_OPENAI_API_KEY": "shared-key",
            },
            clear=True,
        ):
            with self.assertRaisesRegex(LLMConfigError, "AZURE_OPENAI_ENDPOINT"):
                build_chat_model()

    def test_azure_factory_uses_shared_model_as_deployment(self):
        azure_model = Mock(return_value=object())
        with patch.dict(
            os.environ,
            {
                "API_PROVIDER": "azure",
                "LLM_MODEL": "shared-deployment",
                "AZURE_OPENAI_API_KEY": "shared-key",
                "AZURE_OPENAI_ENDPOINT": "https://example.openai.azure.com",
                "AZURE_OPENAI_DEPLOYMENT": "configured-deployment",
            },
            clear=True,
        ), patch(
            "app.llm.provider.importlib.import_module",
            return_value=SimpleNamespace(AzureChatOpenAI=azure_model),
        ):
            build_chat_model()

        azure_model.assert_called_once_with(
            azure_deployment="shared-deployment",
            azure_endpoint="https://example.openai.azure.com",
            api_key="shared-key",
            api_version="2024-02-01",
            temperature=0.1,
        )

    def test_provider_sdk_clients_use_shared_credentials_by_default(self):
        gemini_client = Mock(return_value=object())
        with patch.dict(
            os.environ,
            {
                "API_PROVIDER": "gemini",
                "GEMINI_API_KEY": "shared-key",
                "CODE_ANALYSIS_API_KEY": "analysis-key",
            },
            clear=True,
        ), patch(
            "app.llm.provider.importlib.import_module",
            return_value=SimpleNamespace(Client=gemini_client),
        ):
            result = build_provider_client("gemini", http_options="options")

        self.assertIsNotNone(result)
        gemini_client.assert_called_once_with(
            api_key="shared-key",
            http_options="options",
        )

    def test_stp_execution_uses_shared_factory_for_azure_and_groq(self):
        with patch(
            "app.agents.stp_execution_agent.agent.llm.build_provider_client",
            return_value=object(),
        ) as build_client:
            azure_client = create_llm("azure", "deployment")
            groq_client = create_llm("groq", "llama-model")

        self.assertIsInstance(azure_client, AzureClient)
        self.assertIsInstance(groq_client, GroqClient)
        self.assertEqual(
            [call.args[0] for call in build_client.call_args_list],
            ["azure", "groq"],
        )


if __name__ == "__main__":
    unittest.main()
