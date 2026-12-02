"""Core data model for the Gotham memory map.

District      -> a knowledge domain / folder group (a Gotham district)
MemoryNode    -> one memory file (a 3D building)
MemoryLink    -> a directed relationship between files (a neon arc)
Agent         -> an autonomous AI agent (a beacon that moves around the city)
AgentEvent    -> an append-only telemetry record of what an agent did
"""
from django.db import models
from django.db.models import Q


class District(models.Model):
    class Kind(models.TextChoices):
        MIDTOWN = "midtown", "Wayne Tower (Midtown)"
        NARROWS = "narrows", "The Narrows"
        DOCKS = "docks", "Gotham Docks"
        ARKHAM = "arkham", "Arkham Island"
        CUSTOM = "custom", "Custom"

    slug = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.CUSTOM)
    description = models.TextField(blank=True)
    color = models.CharField(max_length=7, default="#00e5ff", help_text="Hex, e.g. #00e5ff")

    # Map placement: the district's centre on the city plane (x, z) and its radius.
    anchor_x = models.FloatField(default=0.0)
    anchor_z = models.FloatField(default=0.0)
    radius = models.FloatField(default=100.0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class MemoryNode(models.Model):
    class Kind(models.TextChoices):
        MARKDOWN = "markdown", "Markdown"
        JSON = "json", "JSON"
        PYTHON = "python", "Python"
        TEXT = "text", "Text"
        OTHER = "other", "Other"

    # Path relative to the watched workspace root, always POSIX style ("notes/a.md").
    path = models.CharField(max_length=1024, unique=True)
    title = models.CharField(max_length=255)
    district = models.ForeignKey(
        District,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="nodes",
    )
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.OTHER)

    size_bytes = models.PositiveBigIntegerField(default=0)
    content_hash = models.CharField(max_length=64, blank=True)
    frontmatter = models.JSONField(default=dict, blank=True)
    tags = models.JSONField(default=list, blank=True)

    # Spatial placement on the city plane. Height is the building's height.
    x = models.FloatField(default=0.0)
    z = models.FloatField(default=0.0)
    height = models.FloatField(default=1.0)

    access_count = models.PositiveIntegerField(default=0)
    last_accessed_at = models.DateTimeField(null=True, blank=True)
    last_modified_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["path"]
        indexes = [models.Index(fields=["district", "path"])]

    def __str__(self) -> str:
        return self.path

    def link_degree(self) -> int:
        """Number of links touching this file, in either direction."""
        return self.outgoing_links.count() + self.incoming_links.count()


class MemoryLink(models.Model):
    class Kind(models.TextChoices):
        WIKILINK = "wikilink", "Wiki-link"
        IMPORT = "import", "Import"
        SEMANTIC = "semantic", "Semantic"

    source = models.ForeignKey(
        MemoryNode, on_delete=models.CASCADE, related_name="outgoing_links"
    )
    # Resolved target. Null while the link points at a file that does not exist yet.
    # SET_NULL keeps the source's link alive when the target file is deleted.
    target = models.ForeignKey(
        MemoryNode,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="incoming_links",
    )
    # What the source actually wrote, e.g. "Oracle Notes" from [[Oracle Notes]].
    target_ref = models.CharField(max_length=1024)
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.WIKILINK)
    label = models.CharField(max_length=255, blank=True)

    # Drives the particle pulse on the arc in the 3D view.
    pulse_count = models.PositiveIntegerField(default=0)
    last_pulsed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["source", "target_ref", "kind"],
                name="unique_memory_link_per_source_ref_kind",
            ),
            models.CheckConstraint(
                condition=~Q(target_ref=""),
                name="memory_link_target_ref_not_blank",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.source.path} -> {self.target_ref}"


class Agent(models.Model):
    class Status(models.TextChoices):
        IDLE = "idle", "Idle"
        READING = "reading", "Reading"
        WRITING = "writing", "Writing"
        EXECUTING = "executing", "Executing"
        ERROR = "error", "Error"

    name = models.CharField(max_length=64, unique=True)
    slug = models.SlugField(max_length=64, unique=True)
    role = models.CharField(max_length=120, blank=True)
    # Agents defined in the vault (Gotham/Agents/<Provider>/…/*.agent.md) fill these in.
    provider = models.CharField(max_length=32, blank=True, help_text="e.g. Copilot, Claude, Local")
    description = models.TextField(blank=True)
    tools = models.JSONField(default=list, blank=True)
    config_path = models.CharField(max_length=1024, blank=True, help_text="Vault path of the agent's definition file")
    color = models.CharField(max_length=7, default="#ffd60a")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.IDLE)

    # The building the agent's beacon is currently standing on.
    current_node = models.ForeignKey(
        MemoryNode,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="agents_here",
    )
    last_seen_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class AgentEvent(models.Model):
    class Kind(models.TextChoices):
        MOVED = "moved", "Moved"
        READ = "read", "Read"
        WRITE = "write", "Write"
        EXECUTE = "execute", "Execute"
        ERROR = "error", "Error"
        STATUS = "status", "Status"
        NOTE = "note", "Note"

    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name="events")
    node = models.ForeignKey(
        MemoryNode,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="agent_events",
    )
    kind = models.CharField(max_length=16, choices=Kind.choices)
    message = models.TextField(blank=True)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.agent} {self.kind}"


class Mission(models.Model):
    """A request you give Alfred. He plans it as steps for crew agents, then reports back."""

    class Status(models.TextChoices):
        PLANNING = "planning", "Planning"
        AWAITING = "awaiting_approval", "Awaiting approval"
        RUNNING = "running", "Running"
        REPORTING = "reporting", "Reporting"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    class Kind(models.TextChoices):
        MISSION = "mission", "Mission planned by Alfred"
        DIRECT = "direct", "Direct message to one agent"

    request = models.TextField()
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.MISSION)
    model = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.PLANNING)
    reply = models.TextField(blank=True, help_text="Alfred's message when he presents the plan")
    summary = models.TextField(blank=True, help_text="Alfred's final report")
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Mission {self.pk}: {self.request[:40]}"


class MissionStep(models.Model):
    """One task for one crew agent, run by a runner on a machine with the agent's CLI."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending approval"
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        BLOCKED = "blocked", "Needs folder access"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    mission = models.ForeignKey(Mission, on_delete=models.CASCADE, related_name="steps")
    order = models.PositiveSmallIntegerField(default=0)
    agent = models.ForeignKey(Agent, on_delete=models.SET_NULL, null=True, blank=True, related_name="mission_steps")
    instruction = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    output = models.TextField(blank=True)
    error = models.TextField(blank=True)
    runner = models.CharField(max_length=120, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    # Folders outside the vault the agent was refused, waiting for your OK.
    requested_folders = models.JSONField(default=list, blank=True)
    # Folders you approved for this step only; passed to the CLI as --add-dir.
    granted_folders = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["mission", "order"]

    def __str__(self) -> str:
        return f"Step {self.order} of mission {self.mission_id}"
