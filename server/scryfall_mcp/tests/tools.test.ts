import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { SearchCardsTool } from '../src/tools/search-cards.js';
import { GetCardTool } from '../src/tools/get-card.js';
import { GetCardRulingsTool } from '../src/tools/get-card-rulings.js';

// Mock the ScryfallClient
vi.mock('../src/services/scryfall-client.js');

describe('MCP Tools', () => {
  let mockScryfallClient: any;

  beforeEach(() => {
    mockScryfallClient = {
      searchCards: vi.fn(),
      getCard: vi.fn(),
      getCardRulings: vi.fn(),
    };
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  describe('SearchCardsTool', () => {
    let tool: SearchCardsTool;

    beforeEach(() => {
      tool = new SearchCardsTool(mockScryfallClient);
    });

    it('should have correct name and description', () => {
      expect(tool.name).toBe('search_cards');
      expect(tool.description).toContain('Search for Magic: The Gathering cards');
    });

    it('should have correct input schema', () => {
      expect(tool.inputSchema.type).toBe('object');
      expect(tool.inputSchema.properties.query).toBeDefined();
      expect(tool.inputSchema.required).toContain('query');
    });

    it('should validate required query parameter', async () => {
      const result = await tool.execute({});
      expect(result.isError).toBe(true);
      expect(result.content[0].text).toContain('Validation error');
    });

    it('should validate query parameter type', async () => {
      const result = await tool.execute({ query: 123 });
      expect(result.isError).toBe(true);
      expect(result.content[0].text).toContain('Validation error');
    });

    it('should validate limit parameter range', async () => {
      const result = await tool.execute({ query: 'test', limit: 200 });
      expect(result.isError).toBe(true);
      expect(result.content[0].text).toContain('Validation error');
    });

    it('should handle successful search', async () => {
      const mockResponse = {
        total_cards: 1,
        has_more: false,
        data: [{
          id: 'test-id',
          name: 'Lightning Bolt',
          mana_cost: '{R}',
          type_line: 'Instant',
          oracle_text: 'Lightning Bolt deals 3 damage to any target.',
          set_name: 'Alpha',
          rarity: 'common',
          prices: { usd: '1.00' },
          legalities: { modern: 'legal' }
        }]
      };

      mockScryfallClient.searchCards.mockResolvedValue(mockResponse);

      const result = await tool.execute({ query: 'lightning bolt' });
      expect(result.isError).toBeUndefined();
      expect(result.content[0].text).toContain('Lightning Bolt');
      expect(mockScryfallClient.searchCards).toHaveBeenCalledWith({
        query: 'lightning bolt',
        limit: 20,
        page: 1,
        include_extras: false,
        order: undefined,
        unique: 'cards',
        direction: 'auto',
        include_multilingual: false,
        include_variations: false,
        price_range: undefined
      });
    });

    it('should handle no results', async () => {
      const mockResponse = {
        total_cards: 0,
        has_more: false,
        data: []
      };

      mockScryfallClient.searchCards.mockResolvedValue(mockResponse);

      const result = await tool.execute({ query: 'nonexistent card' });
      expect(result.content[0].text).toContain('No cards found');
    });

    it('should handle enhanced search parameters', async () => {
      const mockResponse = {
        total_cards: 1,
        has_more: false,
        data: [{
          id: 'test-id',
          name: 'Lightning Bolt',
          mana_cost: '{R}',
          type_line: 'Instant',
          oracle_text: 'Lightning Bolt deals 3 damage to any target.',
          set_name: 'Alpha',
          rarity: 'common',
          prices: { usd: '1.00' },
          legalities: { modern: 'legal' }
        }]
      };

      mockScryfallClient.searchCards.mockResolvedValue(mockResponse);

      const result = await tool.execute({
        query: 'lightning bolt',
        unique: 'prints',
        direction: 'desc',
        include_multilingual: true,
        include_variations: true,
        price_range: { min: 0.5, max: 2.0, currency: 'usd' }
      });

      expect(result.isError).toBeUndefined();
      expect(result.content[0].text).toContain('Lightning Bolt');
      expect(mockScryfallClient.searchCards).toHaveBeenCalledWith({
        query: 'lightning bolt',
        limit: 20,
        page: 1,
        include_extras: false,
        order: undefined,
        unique: 'prints',
        direction: 'desc',
        include_multilingual: true,
        include_variations: true,
        price_range: { min: 0.5, max: 2.0, currency: 'usd' }
      });
    });

    it('should normalize enum-like search inputs and nested currency fields', async () => {
      mockScryfallClient.searchCards.mockResolvedValue({
        total_cards: 1,
        has_more: false,
        data: [{
          id: 'test-id',
          name: 'Lightning Bolt',
          mana_cost: '{R}',
          type_line: 'Instant',
          oracle_text: 'Lightning Bolt deals 3 damage to any target.',
          set_name: 'Alpha',
          set: 'lea',
          collector_number: '161',
          arena_id: 67330,
          rarity: 'common',
          prices: { usd: '1.00' },
          legalities: { modern: 'legal' }
        }]
      });

      const result = await tool.execute({
        query: '  lightning bolt  ',
        format: 'JSON',
        unique: 'PRINTS',
        direction: 'DESC',
        order: 'USD',
        price_range: { min: 0.5, max: 2.0, currency: 'USD' }
      });

      expect(result.isError).toBeUndefined();
      expect(mockScryfallClient.searchCards).toHaveBeenCalledWith(expect.objectContaining({
        query: 'lightning bolt',
        unique: 'prints',
        direction: 'desc',
        order: 'usd',
        price_range: { min: 0.5, max: 2.0, currency: 'usd' }
      }));
      const parsed = JSON.parse(result.content[0].text);
      expect(parsed.cards[0]).toMatchObject({
        name: 'Lightning Bolt',
        set: 'lea',
        collector_number: '161',
        arena_id: 67330
      });
      expect(result.content[0].text.trim().startsWith('{')).toBe(true);
    });

    it('does not append duplicate game:arena when arena_only is true', async () => {
      mockScryfallClient.searchCards.mockResolvedValue({
        object: 'list',
        total_cards: 1,
        has_more: false,
        data: [{
          id: 'test-id',
          name: 'Goblin Guide',
          mana_cost: '{R}',
          type_line: 'Creature — Goblin Scout',
          oracle_text: 'Haste',
          set_name: 'Zendikar',
          set: 'zen',
          collector_number: '126',
          rarity: 'rare',
          prices: { usd: '5.00' },
          legalities: { brawl: 'legal' }
        }]
      });

      const result = await tool.execute({
        query: 'game:arena legal:brawl t:goblin',
        arena_only: true,
        format: 'json'
      });

      expect(result.isError).toBeUndefined();
      expect(mockScryfallClient.searchCards).toHaveBeenCalledWith(expect.objectContaining({
        query: 'game:arena legal:brawl t:goblin'
      }));
    });

    it('returns a validation error for invalid query syntax before calling search', async () => {
      const result = await tool.execute({ query: '(c:red AND t:creature' });

      expect(result.isError).toBe(true);
      expect(result.content[0].text).toContain('Validation error');
      expect(result.content[0].text.toLowerCase()).toContain('unbalanced parentheses');
      expect(mockScryfallClient.searchCards).not.toHaveBeenCalled();
    });

    it('continues search when validator emits warnings without hard errors', async () => {
      mockScryfallClient.searchCards.mockResolvedValue({
        object: 'list',
        total_cards: 1,
        has_more: false,
        data: [{
          id: 'warn-path-id',
          name: 'Lightning Bolt',
          mana_cost: '{R}',
          type_line: 'Instant',
          oracle_text: 'Lightning Bolt deals 3 damage to any target.',
          set_name: 'Alpha',
          set: 'lea',
          collector_number: '161',
          rarity: 'common',
          prices: { usd: '1.00' },
          legalities: { modern: 'legal' }
        }]
      });

      const result = await tool.execute({ query: 'colr:red t:instant' });

      expect(result.isError).toBeUndefined();
      expect(result.content[0].text).toContain('Lightning Bolt');
      expect(mockScryfallClient.searchCards).toHaveBeenCalledWith(expect.objectContaining({
        query: 'colr:red t:instant'
      }));
    });
  });

  describe('GetCardTool', () => {
    let tool: GetCardTool;

    beforeEach(() => {
      tool = new GetCardTool(mockScryfallClient);
    });

    it('should have correct name and description', () => {
      expect(tool.name).toBe('get_card');
      expect(tool.description).toContain('Get detailed information');
    });

    it('should validate required identifier parameter', async () => {
      const result = await tool.execute({});
      expect(result.isError).toBe(true);
      expect(result.content[0].text).toContain('Validation error');
    });

    it('should handle successful card retrieval', async () => {
      const mockCard = {
        id: 'test-id',
        name: 'Lightning Bolt',
        mana_cost: '{R}',
        type_line: 'Instant',
        oracle_text: 'Lightning Bolt deals 3 damage to any target.',
        set_name: 'Alpha',
        rarity: 'common',
        prices: { usd: '1.00' },
        legalities: { modern: 'legal' }
      };

      mockScryfallClient.getCard.mockResolvedValue(mockCard);

      const result = await tool.execute({ identifier: 'Lightning Bolt' });
      expect(result.isError).toBeUndefined();
      expect(result.content[0].text).toContain('Lightning Bolt');
      expect(result.content[0].text).toContain('Instant');
    });
  });

  describe('GetCardRulingsTool', () => {
    let tool: GetCardRulingsTool;

    beforeEach(() => {
      tool = new GetCardRulingsTool(mockScryfallClient);
    });

    // Only the two checks that don't involve card/ruling data at all --
    // static metadata and input validation, which reject before any client
    // call happens -- live here, mocked, alongside every other tool's tests
    // in this file (this file mocks scryfall-client.js at module scope, so a
    // real ScryfallClient can't be constructed in it). Everything that
    // touches actual ruling data is a real-network test in
    // get-card-rulings.live.test.ts instead.
    it('should have correct name and description', () => {
      expect(tool.name).toBe('get_card_rulings');
      expect(tool.description).toContain('rulings');
    });

    it('should validate required identifier parameter', async () => {
      const result = await tool.execute({});
      expect(result.isError).toBe(true);
      expect(result.content[0].text).toContain('Validation error');
    });
  });

});
