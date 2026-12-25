import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import {
  CallToolRequestSchema,
  ListToolsRequestSchema,
} from "@modelcontextprotocol/sdk/types.js";
import { ScryfallClient } from "./services/scryfall-client.js";
import { RateLimiter } from "./services/rate-limiter.js";
import { CacheService } from "./services/cache-service.js";
import { mcpLogger, ErrorMonitor } from "./services/logger.js";
import {
  ToolExecutionError,
  generateRequestId,
  wrapError,
} from "./types/mcp-errors.js";
import { createNamedRegistry, ToolContract } from "./types/mcp-registry.js";
import { EnvValidators } from "./utils/env-parser.js";
import { APP_VERSION } from "./version.js";

// Tools
import { SearchCardsTool } from "./tools/search-cards.js";
import { GetCardTool } from "./tools/get-card.js";
import { GetCardRulingsTool } from "./tools/get-card-rulings.js";

export const MCP_SERVER_INFO = {
  name: "scryfall-mcp-server",
  version: APP_VERSION,
} as const;

export const MCP_SERVER_CAPABILITIES = {
  tools: {},
} as const;

export function createSdkServer(
  serverInfo: { name: string; version: string } = MCP_SERVER_INFO
): Server {
  return new Server(serverInfo, {
    capabilities: {
      ...MCP_SERVER_CAPABILITIES,
    },
  });
}

export async function createConfiguredServer(
  serverInfo: { name: string; version: string } = MCP_SERVER_INFO
): Promise<{ sdkServer: Server; appServer: ScryfallMCPServer }> {
  const sdkServer = createSdkServer(serverInfo);
  const appServer = new ScryfallMCPServer();
  await appServer.setupHandlers(sdkServer);

  return { sdkServer, appServer };
}

/**
 * Main MCP Server for Scryfall integration
 */
export class ScryfallMCPServer {
  private readonly scryfallClient: ScryfallClient;
  private readonly rateLimiter: RateLimiter;
  private readonly cache: CacheService;
  private readonly tools: Map<string, ToolContract>;

  constructor() {
    // Initialize core services
    this.rateLimiter = new RateLimiter();
    this.cache = new CacheService();
    this.scryfallClient = new ScryfallClient(this.rateLimiter, this.cache);

    this.tools = createNamedRegistry<ToolContract>([
      new SearchCardsTool(this.scryfallClient),
      new GetCardTool(this.scryfallClient),
      new GetCardRulingsTool(this.scryfallClient),
    ]);
  }

  async setupHandlers(server: Server) {
    // List available tools
    server.setRequestHandler(ListToolsRequestSchema, async () => {
      return {
        tools: Array.from(this.tools.values()).map((tool) => ({
          name: tool.name,
          title: tool.title,
          description: tool.description,
          inputSchema: tool.inputSchema,
          annotations: tool.annotations,
          _meta: tool._meta,
        })),
      };
    });

    // Execute tools
    server.setRequestHandler(CallToolRequestSchema, async (request) => {
      const { name, arguments: args } = request.params;
      const requestId = generateRequestId();
      const tool = this.tools.get(name);

      mcpLogger.toolStart(requestId, name, args);

      if (!tool) {
        const error = new ToolExecutionError(
          name,
          new Error("Tool not found"),
          { args },
          requestId
        );
        mcpLogger.toolError(requestId, name, error, args);
        throw error;
      }

      try {
        const result = await tool.execute(args);
        mcpLogger.toolComplete(requestId, name);
        return result;
      } catch (error) {
        const toolError =
          error instanceof Error
            ? new ToolExecutionError(name, error, { args }, requestId)
            : wrapError(error, `Tool execution: ${name}`, requestId);

        ErrorMonitor.trackError(toolError.code, requestId);
        mcpLogger.toolError(requestId, name, toolError, args);
        throw toolError;
      }
    });

  }

  /**
   * Gets server statistics and status
   */
  getStatus() {
    return {
      cache: this.cache.getStats(),
      rateLimiter: this.rateLimiter.getStatus(),
      tools: Array.from(this.tools.keys()),
      monitoring: ErrorMonitor.getMonitoringReport(),
    };
  }

  /**
   * Clears all caches
   */
  clearCaches(): void {
    this.cache.clear();
  }

  /**
   * Resets rate limiter
   */
  resetRateLimiter(): void {
    this.rateLimiter.reset();
  }

  /**
   * Cleanup resources
   */
  async destroy(): Promise<void> {
    this.cache.destroy();
    this.rateLimiter.reset();
    this.scryfallClient.destroy();
  }

  /**
   * Health check endpoint with structured logging
   */
  async healthCheck(): Promise<{
    status: string;
    timestamp: string;
    services: Record<string, string>;
    requestId: string;
  }> {
    const requestId = generateRequestId();
    const startTime = Date.now();

    mcpLogger.healthCheck(requestId, "started");

    const status = {
      status: "healthy",
      timestamp: new Date().toISOString(),
      requestId,
      services: {
        cache: "healthy",
        rateLimiter: "healthy",
        scryfallClient: "healthy",
      },
    };

    // Test cache service
    try {
      this.cache.set("health_check", "test", 1000);
      const cacheTest = this.cache.get("health_check");
      if (cacheTest !== "test") {
        status.services.cache = "unhealthy";
        status.status = "degraded";
        mcpLogger.warn({ requestId, service: "cache" }, "Cache health check failed");
      } else {
        mcpLogger.debug({ requestId, service: "cache" }, "Cache health check passed");
      }
    } catch (error) {
      status.services.cache = "unhealthy";
      status.status = "degraded";
      mcpLogger.error(
        {
          requestId,
          service: "cache",
          error: wrapError(error, "Cache health check", requestId),
        },
        "Cache health check error"
      );
    }

    // Test rate limiter service
    try {
      const rateLimiterStatus = this.rateLimiter.getStatus();
      if (rateLimiterStatus.consecutiveErrors > 5) {
        status.services.rateLimiter = "unhealthy";
        status.status = "degraded";
        mcpLogger.warn(
          {
            requestId,
            service: "rateLimiter",
            consecutiveErrors: rateLimiterStatus.consecutiveErrors,
          },
          "Rate limiter health check failed"
        );
      } else {
        mcpLogger.debug(
          {
            requestId,
            service: "rateLimiter",
            consecutiveErrors: rateLimiterStatus.consecutiveErrors,
          },
          "Rate limiter health check passed"
        );
      }
    } catch (error) {
      status.services.rateLimiter = "unhealthy";
      status.status = "degraded";
      mcpLogger.error(
        {
          requestId,
          service: "rateLimiter",
          error: wrapError(error, "Rate limiter health check", requestId),
        },
        "Rate limiter health check error"
      );
    }

    // Test Scryfall client service only on deep check
    const deepCheck = EnvValidators.healthCheckDeep(process.env.HEALTHCHECK_DEEP);
    if (deepCheck) {
      try {
        await this.scryfallClient.getRandomCard();
        mcpLogger.debug(
          { requestId, service: "scryfallClient" },
          "Scryfall client health check passed"
        );
      } catch (error) {
        status.services.scryfallClient = "unhealthy";
        status.status = "degraded";
        mcpLogger.error(
          {
            requestId,
            service: "scryfallClient",
            error: wrapError(error, "Scryfall client health check", requestId),
          },
          "Scryfall client health check failed"
        );
      }
    }

    const duration = Date.now() - startTime;
    mcpLogger.healthCheck(requestId, status.status, status.services);
    mcpLogger.performance(
      { requestId, operation: "health_check", duration },
      "Health check completed"
    );

    return status;
  }
}
