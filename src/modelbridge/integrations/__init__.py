"""Integration ecosystem.

Phase 8: extensible connector architecture. Integrations declare identity,
version, capabilities, permissions, authentication requirements, supported
operations, and configuration schema.
"""

from __future__ import annotations

from modelbridge.integrations.anthropic import AnthropicConnector
from modelbridge.integrations.asana import AsanaConnector
from modelbridge.integrations.aws import AWSConnector
from modelbridge.integrations.azure import AzureConnector
from modelbridge.integrations.bamboohr import BambooHRConnector
from modelbridge.integrations.bitbucket import BitbucketConnector
from modelbridge.integrations.canva import CanvaConnector
from modelbridge.integrations.cloudflare import CloudflareConnector
from modelbridge.integrations.datadog import DatadogConnector
from modelbridge.integrations.discord import DiscordConnector
from modelbridge.integrations.dropbox import DropboxConnector
from modelbridge.integrations.figma import FigmaConnector
from modelbridge.integrations.gcp import GCPConnector
from modelbridge.integrations.github import GitHubConnector
from modelbridge.integrations.gitlab import GitLabConnector
from modelbridge.integrations.google_workspace import GoogleWorkspaceConnector
from modelbridge.integrations.gusto import GustoConnector
from modelbridge.integrations.hubspot import HubSpotConnector
from modelbridge.integrations.jira import JiraConnector
from modelbridge.integrations.linear import LinearConnector
from modelbridge.integrations.mailchimp import MailchimpConnector
from modelbridge.integrations.mixpanel import MixpanelConnector
from modelbridge.integrations.newrelic import NewRelicConnector
from modelbridge.integrations.notion import NotionConnector
from modelbridge.integrations.ollama import OllamaConnector
from modelbridge.integrations.openai import OpenAIConnector
from modelbridge.integrations.paypal import PayPalConnector
from modelbridge.integrations.quickbooks import QuickBooksConnector
from modelbridge.integrations.registry import (
    IntegrationDescriptor,
    IntegrationRegistry,
    create_integration_registry,
)
from modelbridge.integrations.salesforce import SalesforceConnector
from modelbridge.integrations.sendgrid import SendGridConnector
from modelbridge.integrations.shopify import ShopifyConnector
from modelbridge.integrations.slack import SlackConnector
from modelbridge.integrations.stripe import StripeConnector
from modelbridge.integrations.supabase import SupabaseConnector
from modelbridge.integrations.trello import TrelloConnector
from modelbridge.integrations.vercel import VercelConnector
from modelbridge.integrations.zoom import ZoomConnector


def _tier1_descriptors() -> list[IntegrationDescriptor]:
    return [
        IntegrationDescriptor(
            integration_id="anthropic",
            name="Anthropic",
            integration_type="ai_models",
            capabilities=[
                "anthropic.messages.create",
                "anthropic.models.list",
                "anthropic.completions.create",
            ],
            permissions=["integrations:read", "anthropic:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="cloudflare",
            name="Cloudflare",
            integration_type="cloud_infrastructure",
            capabilities=[
                "cloudflare.zones.list",
                "cloudflare.dns.records.list",
                "cloudflare.security.level.get",
            ],
            permissions=["integrations:read", "cloudflare:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="figma",
            name="Figma",
            integration_type="design",
            capabilities=[
                "figma.files.get",
                "figma.comments.list",
                "figma.images.get",
                "figma.components.list",
            ],
            permissions=["integrations:read", "figma:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="github",
            name="GitHub",
            integration_type="dev_engineering",
            capabilities=[
                "github.repos.list",
                "github.repos.get",
                "github.issues.list",
                "github.pulls.list",
                "github.issues.create",
                "github.pulls.create",
            ],
            permissions=["integrations:read", "github:read", "github:write"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="google_workspace",
            name="Google Workspace",
            integration_type="productivity",
            capabilities=[
                "google.userinfo.get",
                "gmail.messages.list",
                "drive.files.list",
            ],
            permissions=["integrations:read", "google_workspace:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="notion",
            name="Notion",
            integration_type="productivity",
            capabilities=[
                "notion.pages.list",
                "notion.databases.query",
                "notion.blocks.children.list",
                "notion.search",
            ],
            permissions=["integrations:read", "notion:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="ollama",
            name="Ollama",
            integration_type="ai_models",
            capabilities=[
                "ollama.models.list",
                "ollama.chat",
                "ollama.embeddings",
            ],
            permissions=["integrations:read", "ollama:read"],
            auth_scheme="none",
            supported_operations=["read", "actions"],
            config_schema={"base_url": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="openai",
            name="OpenAI",
            integration_type="ai_models",
            capabilities=[
                "openai.chat.completions.create",
                "openai.models.list",
                "openai.embeddings.create",
            ],
            permissions=["integrations:read", "openai:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="slack",
            name="Slack",
            integration_type="crm_sales",
            capabilities=[
                "slack.auth.test",
                "slack.channels.list",
                "slack.chat.postMessage",
            ],
            permissions=["integrations:read", "slack:read", "slack:write"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="stripe",
            name="Stripe",
            integration_type="finance_payments",
            capabilities=[
                "stripe.customers.list",
                "stripe.customers.get",
                "stripe.customers.create",
            ],
            permissions=["integrations:read", "stripe:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="supabase",
            name="Supabase",
            integration_type="dev_engineering",
            capabilities=[
                "supabase.projects.list",
                "supabase.projects.get",
                "supabase.databases.list",
            ],
            permissions=["integrations:read", "supabase:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="vercel",
            name="Vercel",
            integration_type="cloud_infrastructure",
            capabilities=[
                "vercel.projects.list",
                "vercel.deployments.list",
                "vercel.projects.get",
            ],
            permissions=["integrations:read", "vercel:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
    ]


_CONNECTOR_CLASSES = {
    "anthropic": AnthropicConnector,
    "asana": AsanaConnector,
    "cloudflare": CloudflareConnector,
    "discord": DiscordConnector,
    "dropbox": DropboxConnector,
    "figma": FigmaConnector,
    "github": GitHubConnector,
    "google_workspace": GoogleWorkspaceConnector,
    "jira": JiraConnector,
    "linear": LinearConnector,
    "notion": NotionConnector,
    "ollama": OllamaConnector,
    "openai": OpenAIConnector,
    "shopify": ShopifyConnector,
    "slack": SlackConnector,
    "stripe": StripeConnector,
    "supabase": SupabaseConnector,
    "trello": TrelloConnector,
    "vercel": VercelConnector,
    "zoom": ZoomConnector,
    "aws": AWSConnector,
    "azure": AzureConnector,
    "bamboohr": BambooHRConnector,
    "bitbucket": BitbucketConnector,
    "canva": CanvaConnector,
    "datadog": DatadogConnector,
    "gcp": GCPConnector,
    "gitlab": GitLabConnector,
    "gusto": GustoConnector,
    "hubspot": HubSpotConnector,
    "mailchimp": MailchimpConnector,
    "mixpanel": MixpanelConnector,
    "newrelic": NewRelicConnector,
    "paypal": PayPalConnector,
    "quickbooks": QuickBooksConnector,
    "salesforce": SalesforceConnector,
    "sendgrid": SendGridConnector,
}


def _tier2_descriptors() -> list[IntegrationDescriptor]:
    return [
        IntegrationDescriptor(
            integration_id="asana",
            name="Asana",
            integration_type="project_management",
            capabilities=[
                "asana.users.get_me",
                "asana.projects.list",
                "asana.tasks.list",
            ],
            permissions=["integrations:read", "asana:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="discord",
            name="Discord",
            integration_type="communication",
            capabilities=[
                "discord.users.get_me",
                "discord.guilds.list",
                "discord.guilds.channels.list",
            ],
            permissions=["integrations:read", "discord:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="dropbox",
            name="Dropbox",
            integration_type="storage",
            capabilities=[
                "dropbox.users.get_current_account",
                "dropbox.files.list_folder",
                "dropbox.files.get_metadata",
            ],
            permissions=["integrations:read", "dropbox:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="jira",
            name="Jira",
            integration_type="project_management",
            capabilities=[
                "jira.myself.get",
                "jira.projects.list",
                "jira.issues.search",
            ],
            permissions=["integrations:read", "jira:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="linear",
            name="Linear",
            integration_type="project_management",
            capabilities=[
                "linear.viewer.get",
                "linear.teams.list",
                "linear.issues.list",
            ],
            permissions=["integrations:read", "linear:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="shopify",
            name="Shopify",
            integration_type="finance_payments",
            capabilities=[
                "shopify.shop.get",
                "shopify.products.list",
                "shopify.orders.list",
            ],
            permissions=["integrations:read", "shopify:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={
                "credential_ref": {"type": "string"},
                "shop_domain": {"type": "string"},
            },
        ),
        IntegrationDescriptor(
            integration_id="trello",
            name="Trello",
            integration_type="project_management",
            capabilities=[
                "trello.boards.list",
                "trello.lists.list",
                "trello.cards.list",
            ],
            permissions=["integrations:read", "trello:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="zoom",
            name="Zoom",
            integration_type="communication",
            capabilities=[
                "zoom.users.get_me",
                "zoom.meetings.list",
                "zoom.recordings.list",
            ],
            permissions=["integrations:read", "zoom:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
    ]


def _tier3_descriptors() -> list[IntegrationDescriptor]:
    return [
        IntegrationDescriptor(
            integration_id="aws",
            name="AWS",
            integration_type="cloud_infrastructure",
            capabilities=[
                "aws.ec2.instances.list",
                "aws.s3.buckets.list",
            ],
            permissions=["integrations:read", "aws:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="bamboohr",
            name="BambooHR",
            integration_type="hr",
            capabilities=[
                "bamboohr.employees.list",
                "bamboohr.time_off.list",
            ],
            permissions=["integrations:read", "bamboohr:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="datadog",
            name="Datadog",
            integration_type="observability",
            capabilities=[
                "datadog.metrics.query",
                "datadog.monitors.list",
            ],
            permissions=["integrations:read", "datadog:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="gitlab",
            name="GitLab",
            integration_type="dev_engineering",
            capabilities=[
                "gitlab.projects.list",
                "gitlab.issues.list",
                "gitlab.merge_requests.list",
            ],
            permissions=["integrations:read", "gitlab:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="hubspot",
            name="HubSpot",
            integration_type="crm_sales",
            capabilities=[
                "hubspot.contacts.list",
                "hubspot.companies.list",
                "hubspot.deals.list",
            ],
            permissions=["integrations:read", "hubspot:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="mailchimp",
            name="Mailchimp",
            integration_type="marketing",
            capabilities=[
                "mailchimp.lists.list",
                "mailchimp.campaigns.list",
            ],
            permissions=["integrations:read", "mailchimp:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="paypal",
            name="PayPal",
            integration_type="finance_payments",
            capabilities=[
                "paypal.orders.list",
                "paypal.payments.list",
            ],
            permissions=["integrations:read", "paypal:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
    ]


def _tier4_descriptors() -> list[IntegrationDescriptor]:
    return [
        IntegrationDescriptor(
            integration_id="azure",
            name="Azure",
            integration_type="cloud_infrastructure",
            capabilities=[
                "azure.resources.list",
                "azure.virtual_machines.list",
            ],
            permissions=["integrations:read", "azure:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="bitbucket",
            name="Bitbucket",
            integration_type="dev_engineering",
            capabilities=[
                "bitbucket.workspaces.list",
                "bitbucket.repositories.list",
            ],
            permissions=["integrations:read", "bitbucket:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="canva",
            name="Canva",
            integration_type="design",
            capabilities=[
                "canva.designs.list",
                "canva.folders.list",
            ],
            permissions=["integrations:read", "canva:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="gcp",
            name="Google Cloud",
            integration_type="cloud_infrastructure",
            capabilities=[
                "gcp.projects.list",
                "gcp.compute.instances.list",
            ],
            permissions=["integrations:read", "gcp:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="gusto",
            name="Gusto",
            integration_type="hr",
            capabilities=[
                "gusto.employees.list",
                "gusto.payrolls.list",
            ],
            permissions=["integrations:read", "gusto:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="mixpanel",
            name="Mixpanel",
            integration_type="analytics",
            capabilities=[
                "mixpanel.events.export",
                "mixpanel.funnels.query",
            ],
            permissions=["integrations:read", "mixpanel:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="newrelic",
            name="New Relic",
            integration_type="observability",
            capabilities=[
                "newrelic.accounts.list",
                "newrelic.entities.list",
            ],
            permissions=["integrations:read", "newrelic:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="quickbooks",
            name="QuickBooks",
            integration_type="finance_payments",
            capabilities=[
                "quickbooks.customers.list",
                "quickbooks.invoices.list",
            ],
            permissions=["integrations:read", "quickbooks:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="salesforce",
            name="Salesforce",
            integration_type="crm_sales",
            capabilities=[
                "salesforce.query",
                "salesforce.objects.describe",
            ],
            permissions=["integrations:read", "salesforce:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
        IntegrationDescriptor(
            integration_id="sendgrid",
            name="SendGrid",
            integration_type="marketing",
            capabilities=[
                "sendgrid.campaigns.list",
                "sendgrid.marketing.contacts.list",
            ],
            permissions=["integrations:read", "sendgrid:read"],
            auth_scheme="credential_ref",
            supported_operations=["read", "actions"],
            config_schema={"credential_ref": {"type": "string"}},
        ),
    ]


def build_tier1_registry() -> IntegrationRegistry:
    """Build and return the Tier 1 integration registry with all providers registered."""
    registry = create_integration_registry()
    for descriptor in _tier1_descriptors():
        registry.register(descriptor)
    return registry


def build_tier2_registry() -> IntegrationRegistry:
    """Build and return the Tier 2 integration registry with all providers registered."""
    registry = create_integration_registry()
    for descriptor in _tier2_descriptors():
        registry.register(descriptor)
    return registry


def build_tier3_registry() -> IntegrationRegistry:
    """Build and return the Tier 3 integration registry with all providers registered."""
    registry = create_integration_registry()
    for descriptor in _tier3_descriptors():
        registry.register(descriptor)
    return registry


def build_tier4_registry() -> IntegrationRegistry:
    """Build and return the Tier 4 integration registry with all providers registered."""
    registry = create_integration_registry()
    for descriptor in _tier4_descriptors():
        registry.register(descriptor)
    return registry


def build_registry() -> IntegrationRegistry:
    """Build and return the combined Tier 1 + Tier 2 + Tier 3 + Tier 4 registry."""
    registry = create_integration_registry()
    for descriptor in (
        _tier1_descriptors() + _tier2_descriptors() + _tier3_descriptors() + _tier4_descriptors()
    ):
        registry.register(descriptor)
    return registry


def connector_for(integration_id: str, **kwargs: object) -> object:
    """Instantiate the connector class for a registered integration ID."""
    cls = _CONNECTOR_CLASSES.get(integration_id)
    if cls is None:
        raise KeyError(f"no connector registered for integration {integration_id!r}")
    return cls(**kwargs)


__all__ = [
    "IntegrationDescriptor",
    "IntegrationRegistry",
    "build_registry",
    "build_tier1_registry",
    "build_tier2_registry",
    "build_tier3_registry",
    "build_tier4_registry",
    "connector_for",
    "create_integration_registry",
]
