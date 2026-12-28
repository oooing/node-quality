"""AI-specific suffixes shared by local Clash, NAS and both Shadowrocket formats."""
from catalog import PanelError

# Keep shared login, CDN and social-network roots out of these rules. An
# allowlist for a firewall is broader than a list for routing only AI traffic.
# Sources and exclusions are documented in docs/ai-domains.md.
# A regional Vertex endpoint is a sibling of aiplatform.googleapis.com, so
# matching the global endpoint cannot cover it. Don't match all of googleapis.com.
VERTEX_REGIONS = (
    'us-west1', 'us-west4', 'us-central1', 'us-east1', 'us-east4', 'us-east5', 'us-south1',
    'northamerica-northeast1', 'southamerica-east1',
    'europe-west1', 'europe-west2', 'europe-west3', 'europe-west4', 'europe-west6',
    'europe-west8', 'europe-west9', 'europe-north1', 'europe-central2', 'europe-southwest1',
    'asia-south1', 'asia-southeast1', 'asia-east1', 'asia-east2', 'asia-northeast1',
    'asia-northeast3', 'australia-southeast1', 'me-west1', 'me-central1', 'me-central2',
)

COMPANY_DOMAINS = {
    'Meta': (
        'meta.ai', 'muse.ai', 'metaaivm.com', 'metaaiusercontent.com',
        'ai.meta.com', 'aidemos.meta.com', 'llama.com', 'vibes.ai',
    ),
    'OpenAI': (
        'openai.com', 'chatgpt.com', 'oaistatic.com', 'oaiusercontent.com',
        'oaistatsig.com', 'openaimerge.com', 'chat.com', 'searchgpt.com', 'sora.com',
        'chatgpt.livekit.cloud', 'openai.com.cdn.cloudflare.net', 'openaicom.imgix.net',
        'openaiassets.blob.core.windows.net', 'openaicomproductionae4b.blob.core.windows.net',
        'openaiapi-site.azureedge.net', 'production-openaicom-storage.azureedge.net',
        'openaicom-api-bdcpf8c6d2e9atf6.z01.azurefd.net',
    ),
    'Anthropic': (
        'anthropic.com', 'claude.ai', 'claude.com', 'claude.app', 'clau.de',
        'claudeusercontent.com', 'claudemcpcontent.com', 'claudemcpclient.com',
        'claude.dev', 'claude.new', 'claude.site', 'claudepages.dev', 'antspace.dev',
        'ant.dev', 'anthropic.team', 'claudestudio.com', 'servd-anthropic-website.b-cdn.net',
    ),
    'Google': (
        # Gemini app, Workspace AI, DeepMind and Gemma.
        'gemini.google.com', 'gemini.google', 'gemini.gstatic.com', 'bard.google.com',
        'geminiweb-pa.clients.google.com', 'geminiweb-pa.clients6.google.com',
        'geller-pa.googleapis.com', 'proactivebackend-pa.googleapis.com',
        'robinfrontend-pa.googleapis.com', 'appsgenaiserver-pa.clients.google.com',
        'appsgenaiserver-pa.clients6.google.com', 'appsgenaiserver-pa.googleapis.com',
        'deepmind.google', 'deepmind.com', 'gemma.ai', 'g.ai',
        # AI Studio, Gemini API and Vertex AI.
        'aistudio.google.com', 'ai.google.dev', 'ai.dev', 'ai.studio', 'generativeai.google',
        'makersuite.google.com', 'generativelanguage.googleapis.com',
        'alkalicore-pa.clients.google.com', 'alkalicore-pa.clients6.google.com',
        'alkalimakersuite-pa.clients.google.com', 'alkalimakersuite-pa.clients6.google.com',
        'alkalimakersuiteapplets.pa.clients.google.com', 'alkalimakersuiteapplets.pa.clients6.google.com',
        'webchannel-alkalimakersuite-pa.clients.google.com', 'webchannel-alkalimakersuite-pa.clients6.google.com',
        'aiplatform.googleapis.com', 'aiplatform.mtls.googleapis.com',
        'aiplatform.us.rep.googleapis.com', 'aiplatform.eu.rep.googleapis.com',
        *(f'{region}-aiplatform.googleapis.com' for region in VERTEX_REGIONS),
        # Code Assist, Gemini CLI, Antigravity and Jules.
        'cloudcode-pa.googleapis.com', 'daily-cloudcode-pa.googleapis.com',
        'autopush-cloudcode-pa.googleapis.com', 'cloudaicompanion.googleapis.com',
        'aicode.googleapis.com', 'aicode.clients.google.com', 'aicode.clients6.google.com',
        'aida.googleapis.com', 'businessaicode.googleapis.com', 'businessaicode.mtls.googleapis.com',
        'businessaicode.us.rep.googleapis.com', 'businessaicode.eu.rep.googleapis.com',
        'antigravity.google', 'antigravity.google.com', 'antigravity-pa.googleapis.com',
        'antigravity.googleapis.com', 'antigravity.static.usercontent.goog',
        'antigravity-unleash.goog', 'jules.google', 'jules.google.com',
        # NotebookLM, Flow, other Labs apps and their dedicated backends.
        'notebooklm.google.com', 'notebooklm.google', 'notebook.google.com', 'notebook.google',
        'notebooklm-pa.googleapis.com', 'notebooklm.googleapis.com', 'labstailwind.pa.googleapis.com',
        'labs.google', 'labs.google.com', 'flow.google', 'flow.google.com', 'aisandbox-pa.googleapis.com',
        'opal.google', 'opal.google.com', 'stitch.withgoogle.com',
    ),
}

COMPANIES = {domain: company for company, names in COMPANY_DOMAINS.items() for domain in names}
DOMAINS = list(COMPANIES)
# These parent domains only label rules already supplied by the user.
DISPLAY_COMPANIES = {**COMPANIES, 'google.com': 'Google', 'googleapis.com': 'Google', 'auth0.com': 'Okta（Auth0）'}

# The script is checked byte for byte before updating it. Never expand a legacy
# script on read, subscription refresh, or restore of a pre-upgrade snapshot.
META_ONLY = 1
CURRENT_VERSION = 2
SCRIPT_DOMAINS = {0: (), META_ONLY: ('meta.ai', 'muse.ai'), CURRENT_VERSION: DOMAINS}


def company_for(domain):
    while domain:
        if domain in DISPLAY_COMPANIES:
            return DISPLAY_COMPANIES[domain]
        domain = domain.partition('.')[2]
    return '未识别'


def describe(rules, mode, targets, planned):
    if not isinstance(rules, list) or not mode:
        raise PanelError('无法读取当前分流规则。')
    domains = {}
    other = 0
    for rule in rules:
        if rule.get('proxy') not in targets:
            continue
        kind = rule.get('type')
        if kind not in ('Domain', 'DomainSuffix'):
            other += 1
            continue
        domain = rule['payload'].strip().lower().rstrip('.')
        domains[domain] = kind == 'DomainSuffix' or domains.get(domain, False)
    rows = [dict(domain=name, suffix=suffix) for name, suffix in domains.items()]
    pending = [name for name in planned if not domains.get(name)]
    companies = {name: company_for(name) for name in (*domains, *pending)}
    return dict(loaded=rows, pending=pending, companies=companies, other=other, ruleMode=mode.lower() == 'rule')
