import { z } from "zod";
import {
  SearchCardsParamsSchema,
  GetCardParamsSchema,
  ValidationError,
} from "../types/mcp-types.js";
import {
  validateScryfallQuery as validateScryfallQueryCore,
  type ValidationResult as QueryValidationResult,
} from "./query-validator.js";

/**
 * Validates search cards parameters
 */
export function validateSearchCardsParams(params: unknown) {
  try {
    return SearchCardsParamsSchema.parse(params);
  } catch (error) {
    if (error instanceof z.ZodError) {
      const firstError = error.issues[0];
      throw new ValidationError(
        `Invalid parameter '${firstError.path.join(".")}': ${firstError.message}`,
        firstError.path.join(".")
      );
    }
    throw error;
  }
}

/**
 * Validates get card parameters
 */
export function validateGetCardParams(params: unknown) {
  try {
    return GetCardParamsSchema.parse(params);
  } catch (error) {
    if (error instanceof z.ZodError) {
      const firstError = error.issues[0];
      throw new ValidationError(
        `Invalid parameter '${firstError.path.join(".")}': ${firstError.message}`,
        firstError.path.join(".")
      );
    }
    throw error;
  }
}

export type ValidationResult = QueryValidationResult;

export function validateScryfallQuerySync(query: string): ValidationResult {
  return validateScryfallQueryCore(query);
}

export function validateScryfallQuery(query: string): Promise<ValidationResult> {
  return Promise.resolve(validateScryfallQuerySync(query));
}

/**
 * Validates card identifier format
 */
export function validateCardIdentifier(identifier: string): void {
  if (!identifier || identifier.trim().length === 0) {
    throw new ValidationError("Card identifier cannot be empty");
  }

  // Check if it's a UUID (Scryfall ID)
  const uuidRegex = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
  if (uuidRegex.test(identifier)) {
    return; // Valid UUID
  }

  // Check if it's a set code + collector number format (e.g., "dom/123")
  const setCollectorRegex = /^[a-z0-9]{3,4}\/\d+[a-z]?$/i;
  if (setCollectorRegex.test(identifier)) {
    return; // Valid set/collector format
  }

  // Otherwise, assume it's a card name - validate basic constraints
  if (identifier.length > 200) {
    throw new ValidationError("Card name is too long (max 200 characters)");
  }

  // Check for potentially problematic characters
  if (/[<>{}[\]\\]/.test(identifier)) {
    throw new ValidationError("Card name contains invalid characters");
  }
}

