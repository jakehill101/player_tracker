"""
Backend storage using Google Sheets for player data.
"""
import gspread
from google.oauth2.service_account import Credentials
import json
from typing import Dict, List, Optional
import re
from datetime import datetime

SHOP_HEADERS = ['Item Name', 'Price', 'Currency', 'Description', 'Stock']
# Optional dates, in columns F and G. Blank means always on sale.
SHOP_DATE_HEADERS = ['From', 'Until']

ADVENTURE_LOG_HEADERS = ['Player ID', 'Name', 'Adventure', 'Ending', 'Date', 'Status']


class AdventureLogError(Exception):
    """The adventure log couldn't be read or written, so completion can't be trusted."""


class PlayerLookupError(Exception):
    """The Players sheet couldn't be read, so we can't tell whether a player exists.

    Raised instead of returning None so callers never create a duplicate row
    for a player who is already on the sheet.
    """


PLAYER_HEADERS = ['Player ID', 'Name', 'Sessions', 'Copper', 'Inventory']


def _normalise_id(value) -> str:
    """Discord IDs as comparable strings: trimmed, and without a '.0' left by Sheets."""
    text = str(value).strip()
    if text.endswith('.0') and text[:-2].isdigit():
        text = text[:-2]
    return text


class PlayerStorage:
    """Manages player data in Google Sheets."""
    
    def __init__(self, sheet_id: str, credentials_file: str = 'credentials.json'):
        """
        Initialize the storage backend.
        
        Args:
            sheet_id: Google Sheets ID
            credentials_file: Path to Google service account credentials
        """
        self.sheet_id = sheet_id
        scopes = [
            'https://www.googleapis.com/auth/spreadsheets',
            'https://www.googleapis.com/auth/drive'
        ]
        
        try:
            creds = Credentials.from_service_account_file(credentials_file, scopes=scopes)
            self.client = gspread.authorize(creds)
            self.spreadsheet = self.client.open_by_key(sheet_id)
            self._ensure_worksheets()
        except Exception as e:
            print(f"Warning: Could not connect to Google Sheets: {e}")
            self.client = None
            self.spreadsheet = None
    
    def _ensure_worksheets(self):
        """Ensure required worksheets exist."""
        if not self.spreadsheet:
            return
            
        try:
            self.players_sheet = self.spreadsheet.worksheet('Players')
            # Check if headers exist, if not add them
            existing_data = self.players_sheet.get_all_values()
            if not existing_data or len(existing_data) == 0:
                self.players_sheet.append_row(['Player ID', 'Name', 'Sessions', 'Copper', 'Inventory'])
            elif existing_data[0] != ['Player ID', 'Name', 'Sessions', 'Copper', 'Inventory']:
                # Headers exist but are incorrect, insert them at the top
                self.players_sheet.insert_row(['Player ID', 'Name', 'Sessions', 'Copper', 'Inventory'], 1)
        except gspread.exceptions.WorksheetNotFound:
            self.players_sheet = self.spreadsheet.add_worksheet('Players', 100, 10)
            self.players_sheet.append_row(['Player ID', 'Name', 'Sessions', 'Copper', 'Inventory'])
        
        # Training sheet for skills and languages
        try:
            self.training_sheet = self.spreadsheet.worksheet('Training')
            existing_data = self.training_sheet.get_all_values()
            if not existing_data or len(existing_data) == 0:
                self.training_sheet.append_row(['Player ID', 'Training Type', 'Skill/Language', 'Days Spent', 'Days Required', 'Status'])
        except gspread.exceptions.WorksheetNotFound:
            self.training_sheet = self.spreadsheet.add_worksheet('Training', 100, 10)
            self.training_sheet.append_row(['Player ID', 'Training Type', 'Skill/Language', 'Days Spent', 'Days Required', 'Status'])
        
        # Training options sheet
        # Define default training options once
        default_skills = [
            ['Skill', 'Acrobatics', 'Dexterity-based physical agility'],
            ['Skill', 'Animal Handling', 'Wisdom-based creature interaction'],
            ['Skill', 'Arcana', 'Intelligence-based magical knowledge'],
            ['Skill', 'Athletics', 'Strength-based physical prowess'],
            ['Skill', 'Deception', 'Charisma-based lying and misdirection'],
            ['Skill', 'History', 'Intelligence-based historical knowledge'],
            ['Skill', 'Insight', 'Wisdom-based reading people'],
            ['Skill', 'Intimidation', 'Charisma-based threats and fear'],
            ['Skill', 'Investigation', 'Intelligence-based searching and deduction'],
            ['Skill', 'Medicine', 'Wisdom-based healing knowledge'],
            ['Skill', 'Nature', 'Intelligence-based natural world knowledge'],
            ['Skill', 'Perception', 'Wisdom-based awareness'],
            ['Skill', 'Performance', 'Charisma-based entertainment'],
            ['Skill', 'Persuasion', 'Charisma-based convincing others'],
            ['Skill', 'Religion', 'Intelligence-based religious knowledge'],
            ['Skill', 'Sleight of Hand', 'Dexterity-based manual tricks'],
            ['Skill', 'Stealth', 'Dexterity-based hiding and sneaking'],
            ['Skill', 'Survival', 'Wisdom-based wilderness skills'],
        ]
        default_languages = [
            ['Language', 'Common', 'Standard language'],
            ['Language', 'Dwarvish', 'Language of dwarves'],
            ['Language', 'Elvish', 'Language of elves'],
            ['Language', 'Giant', 'Language of giants'],
            ['Language', 'Gnomish', 'Language of gnomes'],
            ['Language', 'Goblin', 'Language of goblinoids'],
            ['Language', 'Halfling', 'Language of halflings'],
            ['Language', 'Orc', 'Language of orcs'],
            ['Language', 'Abyssal', 'Language of demons'],
            ['Language', 'Celestial', 'Language of celestials'],
            ['Language', 'Draconic', 'Language of dragons'],
            ['Language', 'Deep Speech', 'Language of aberrations'],
            ['Language', 'Infernal', 'Language of devils'],
            ['Language', 'Primordial', 'Language of elementals'],
            ['Language', 'Sylvan', 'Language of fey'],
            ['Language', 'Undercommon', 'Language of the Underdark'],
        ]
        
        try:
            self.training_options_sheet = self.spreadsheet.worksheet('TrainingOptions')
            existing_data = self.training_options_sheet.get_all_values()
            if not existing_data or len(existing_data) == 0:
                self.training_options_sheet.append_row(['Type', 'Name', 'Description'])
                for skill in default_skills:
                    self.training_options_sheet.append_row(skill)
                for lang in default_languages:
                    self.training_options_sheet.append_row(lang)
        except gspread.exceptions.WorksheetNotFound:
            self.training_options_sheet = self.spreadsheet.add_worksheet('TrainingOptions', 100, 10)
            self.training_options_sheet.append_row(['Type', 'Name', 'Description'])
            for skill in default_skills:
                self.training_options_sheet.append_row(skill)
            for lang in default_languages:
                self.training_options_sheet.append_row(lang)
        
        # Timekeeper data sheet
        try:
            self.timekeeper_sheet = self.spreadsheet.worksheet('Timekeeper')
            existing_data = self.timekeeper_sheet.get_all_values()
            if not existing_data or len(existing_data) == 0:
                self.timekeeper_sheet.append_row(['Key', 'Value'])
                self.timekeeper_sheet.append_row(['current_game_time', ''])
                self.timekeeper_sheet.append_row(['last_real_time', ''])
        except gspread.exceptions.WorksheetNotFound:
            self.timekeeper_sheet = self.spreadsheet.add_worksheet('Timekeeper', 100, 10)
            self.timekeeper_sheet.append_row(['Key', 'Value'])
            self.timekeeper_sheet.append_row(['current_game_time', ''])
            self.timekeeper_sheet.append_row(['last_real_time', ''])
        
        # Inn configuration sheet
        try:
            self.inn_sheet = self.spreadsheet.worksheet('Inn')
            existing_data = self.inn_sheet.get_all_values()
            if not existing_data or len(existing_data) == 0:
                self.inn_sheet.append_row(['Player ID', 'Exempt', 'Custom Cost'])
        except gspread.exceptions.WorksheetNotFound:
            self.inn_sheet = self.spreadsheet.add_worksheet('Inn', 100, 10)
            self.inn_sheet.append_row(['Player ID', 'Exempt', 'Custom Cost'])

        # Adventure log: one row per finished adventure, so each can be done once
        try:
            self.adventure_log_sheet = self.spreadsheet.worksheet('AdventureLog')
            existing_data = self.adventure_log_sheet.get_all_values()
            if not existing_data or len(existing_data) == 0:
                self.adventure_log_sheet.append_row(ADVENTURE_LOG_HEADERS)
        except gspread.exceptions.WorksheetNotFound:
            self.adventure_log_sheet = self.spreadsheet.add_worksheet('AdventureLog', 100, 10)
            self.adventure_log_sheet.append_row(ADVENTURE_LOG_HEADERS)
        
        try:
            self.shop_sheet = self.spreadsheet.worksheet('Shop')
            # Check if headers exist, if not add them
            existing_data = self.shop_sheet.get_all_values()
            if not existing_data or len(existing_data) == 0:
                self.shop_sheet.append_row(['Item Name', 'Price', 'Currency', 'Description', 'Stock'])
                # Add some default items
                self.shop_sheet.append_row(['Health Potion', '50', 'gp', 'Restores 50 HP', '10'])
                self.shop_sheet.append_row(['Mana Potion', '40', 'gp', 'Restores 30 MP', '10'])
                self.shop_sheet.append_row(['Sword', '100', 'gp', 'A basic sword', '5'])
                self.shop_sheet.append_row(['Shield', '80', 'gp', 'A basic shield', '5'])
                existing_data = [SHOP_HEADERS]
            elif existing_data[0][:5] != SHOP_HEADERS:
                # Headers exist but are incorrect, insert them at the top
                self.shop_sheet.insert_row(SHOP_HEADERS, 1)
                existing_data = [SHOP_HEADERS]
            self._ensure_shop_date_headers(existing_data[0])
        except gspread.exceptions.WorksheetNotFound:
            self.shop_sheet = self.spreadsheet.add_worksheet('Shop', 100, 10)
            self.shop_sheet.append_row(['Item Name', 'Price', 'Currency', 'Description', 'Stock'])
            # Add some default items
            self.shop_sheet.append_row(['Health Potion', '50', 'gp', 'Restores 50 HP', '10'])
            self.shop_sheet.append_row(['Mana Potion', '40', 'gp', 'Restores 30 MP', '10'])
            self.shop_sheet.append_row(['Sword', '100', 'gp', 'A basic sword', '5'])
            self.shop_sheet.append_row(['Shield', '80', 'gp', 'A basic shield', '5'])
            self._ensure_shop_date_headers(SHOP_HEADERS)

    def _ensure_shop_date_headers(self, header_row):
        """Add the From and Until headings to an older Shop sheet that lacks them."""
        try:
            needed = len(SHOP_HEADERS) + len(SHOP_DATE_HEADERS)
            if self.shop_sheet.col_count < needed:
                self.shop_sheet.add_cols(needed - self.shop_sheet.col_count)
            for column, heading in enumerate(SHOP_DATE_HEADERS, start=len(SHOP_HEADERS) + 1):
                current = header_row[column - 1].strip() if len(header_row) >= column else ''
                if not current:
                    self.shop_sheet.update_cell(1, column, heading)
        except Exception as e:
            # The shop still works without dates, so don't stop the bot starting
            print(f"Couldn't add the shop date columns: {e}")
    
    def _find_player_rows(self, player_id: str) -> List[tuple]:
        """Return (row_number, row_values) for every Players row with this Discord ID.

        Reads raw cell values and compares trimmed strings, so an ID with stray
        whitespace or stored as a number still matches. Lets read errors through:
        callers must not mistake "couldn't read the sheet" for "no such player".
        """
        wanted = _normalise_id(player_id)
        rows = self.players_sheet.get_all_values()
        return [
            (row_num, row)
            for row_num, row in enumerate(rows[1:], start=2)
            if row and _normalise_id(row[0]) == wanted
        ]

    @staticmethod
    def _player_from_row(row_num: int, row: List) -> Dict:
        """Build a player dict from a raw Players row (columns A-E)."""
        def cell(i, default=''):
            return row[i] if i < len(row) else default

        def safe_int(value):
            try:
                return int(float(value))
            except (ValueError, TypeError):
                return 0

        inventory = cell(4, '[]')
        try:
            inventory = json.loads(inventory) if inventory else []
        except (json.JSONDecodeError, TypeError):
            inventory = []

        return {
            'player_id': _normalise_id(cell(0)),
            'name': cell(1),
            'xp': safe_int(cell(2)),
            'copper': safe_int(cell(3)),
            'inventory': inventory,
            'row': row_num
        }

    def get_player(self, player_id: str) -> Optional[Dict]:
        """Get player data by Discord ID.

        Returns None if the player isn't on the sheet, or if the sheet can't be
        read (logged). Use get_or_create_player when a missing player should be
        added: it raises on read errors rather than guessing.
        """
        if not self.players_sheet:
            return None

        try:
            matches = self._find_player_rows(player_id)
        except Exception as e:
            print(f"Error getting player: {e}")
            return None
        if not matches:
            return None
        if len(matches) > 1:
            print(f"Warning: {len(matches)} Players rows for {player_id} "
                  f"(rows {[m[0] for m in matches]}); using row {matches[0][0]}")
        return self._player_from_row(*matches[0])

    def get_or_create_player(self, player_id: str, name: str) -> Dict:
        """Find a player by Discord ID, adding a row only if the ID isn't on the sheet.

        The Discord ID is the only key. If the player's display name has changed,
        the Name cell on their existing row is updated; no new row is written.

        Raises PlayerLookupError if the sheet can't be read, so a rate limit or
        network blip can never create a duplicate row.
        """
        if not self.players_sheet:
            return {
                'player_id': str(player_id),
                'name': name,
                'xp': 0,
                'copper': 0,
                'inventory': []
            }

        try:
            matches = self._find_player_rows(player_id)
        except Exception as e:
            raise PlayerLookupError(f"Couldn't read the Players sheet: {e}") from e

        if matches:
            if len(matches) > 1:
                print(f"Warning: {len(matches)} Players rows for {player_id} "
                      f"(rows {[m[0] for m in matches]}); using row {matches[0][0]}")
            player = self._player_from_row(*matches[0])
            if name and player['name'] != name:
                try:
                    self.players_sheet.update_cell(player['row'], 2, name)
                    player['name'] = name
                except Exception as e:
                    # A stale name is harmless; carry on with the existing row.
                    print(f"Could not update name for {player_id}: {e}")
            return player

        self.players_sheet.append_row([str(player_id), name, 0, 0, '[]'])
        # Row number counted after the append (see BUG_FIXES.md, bug 1).
        next_row = len(self.players_sheet.get_all_values())
        return {
            'player_id': str(player_id),
            'name': name,
            'xp': 0,
            'copper': 0,
            'inventory': [],
            'row': next_row
        }

    def create_player(self, player_id: str, name: str) -> Dict:
        """Kept for older callers. Same as get_or_create_player: never adds a
        second row for an ID that's already on the sheet."""
        return self.get_or_create_player(player_id, name)

    def update_player(self, player_id: str, player_data: Optional[Dict] = None, **kwargs):
        """
        Update player data.
        
        Args:
            player_id: Discord ID of the player
            player_data: Optional cached player data (from recent get_player or create_player)
            **kwargs: Fields to update (xp, copper, inventory)
        """
        if not self.players_sheet:
            return False
            
        try:
            # Use provided player_data if available, otherwise fetch it
            player = player_data if player_data else self.get_player(player_id)
            if not player:
                print(f"Warning: Player {player_id} not found for update")
                return False
            
            row = player.get('row')
            if not row:
                print(f"Warning: No row number for player {player_id}")
                return False
            
            # Collect all updates to do them in a single batch
            updates = []
            
            if 'xp' in kwargs:
                updates.append({'range': f'C{row}', 'values': [[kwargs['xp']]]})
            if 'copper' in kwargs:
                updates.append({'range': f'D{row}', 'values': [[kwargs['copper']]]})
            if 'inventory' in kwargs:
                inventory_json = json.dumps(kwargs['inventory'])
                updates.append({'range': f'E{row}', 'values': [[inventory_json]]})
            
            # Perform batch update if there are any updates
            if updates:
                self.players_sheet.batch_update(updates)
            return True
        except Exception as e:
            print(f"Error updating player: {e}")
            return False
    
    def get_shop_items(self) -> List[Dict]:
        """Get all shop items."""
        if not self.shop_sheet:
            return []
            
        try:
            records = self.shop_sheet.get_all_records()
            items = []
            for idx, record in enumerate(records, start=2):  # Start at 2 (header is row 1)
                # Skip items with empty or missing name
                item_name = record.get('Item Name', '').strip()
                if not item_name:
                    continue
                
                try:
                    price = int(record.get('Price', 0))
                except (ValueError, TypeError):
                    price = 0
                
                # Get currency type (default to 'gp' for backwards compatibility)
                currency = str(record.get('Currency') or 'gp').strip().lower()
                if currency not in ['cp', 'sp', 'gp']:
                    currency = 'gp'
                
                try:
                    stock = int(record.get('Stock', -1))  # -1 means unlimited
                except (ValueError, TypeError):
                    stock = -1
                
                items.append({
                    'name': item_name,
                    'price': price,
                    'currency': currency,
                    'description': record.get('Description', '').strip(),
                    'stock': stock,
                    'available_from': str(record.get('From') or '').strip(),
                    'available_until': str(record.get('Until') or '').strip(),
                    'row': idx
                })
            return items
        except Exception as e:
            print(f"Error getting shop items: {e}")
            return []
    
    def update_item_stock(self, item_name: str, new_stock: int):
        """Update stock for a shop item."""
        if not self.shop_sheet:
            return False
            
        try:
            items = self.get_shop_items()
            for item in items:
                if item['name'].lower() == item_name.lower():
                    self.shop_sheet.update_cell(item['row'], 5, new_stock)
                    return True
            return False
        except Exception as e:
            print(f"Error updating stock: {e}")
            return False
    
    def add_shop_item(self, name: str, price: int, currency: str, description: str, stock: int = -1,
                      available_from: str = '', available_until: str = ''):
        """Add a new item to the shop. Dates are YYYY-MM-DD, blank for always."""
        if not self.shop_sheet:
            return False
            
        try:
            self.shop_sheet.append_row([name, price, currency, description, stock,
                                        available_from, available_until])
            return True
        except Exception as e:
            print(f"Error adding shop item: {e}")
            return False
    
    def remove_shop_item(self, item_name: str):
        """Remove an item from the shop."""
        if not self.shop_sheet:
            return False
            
        try:
            items = self.get_shop_items()
            for item in items:
                if item['name'].lower() == item_name.lower():
                    self.shop_sheet.delete_rows(item['row'])
                    return True
            return False
        except Exception as e:
            print(f"Error removing shop item: {e}")
            return False
    
    def clear_shop(self):
        """Clear all shop items (keeping headers)."""
        if not self.shop_sheet:
            return False
            
        try:
            # Get all rows except header
            num_rows = len(self.shop_sheet.get_all_values())
            if num_rows > 1:
                self.shop_sheet.delete_rows(2, num_rows)
            return True
        except Exception as e:
            print(f"Error clearing shop: {e}")
            return False
    
    # Training methods
    def get_training_options(self, training_type: Optional[str] = None) -> List[Dict]:
        """Get available training options (skills or languages)."""
        if not hasattr(self, 'training_options_sheet') or not self.training_options_sheet:
            return []
        
        try:
            records = self.training_options_sheet.get_all_records()
            options = []
            for record in records:
                option_type = record.get('Type', '').strip()
                if training_type and option_type.lower() != training_type.lower():
                    continue
                options.append({
                    'type': option_type,
                    'name': record.get('Name', '').strip(),
                    'description': record.get('Description', '').strip()
                })
            return options
        except Exception as e:
            print(f"Error getting training options: {e}")
            return []
    
    def get_player_training(self, player_id: str) -> List[Dict]:
        """Get player's current training progress."""
        if not hasattr(self, 'training_sheet') or not self.training_sheet:
            return []
        
        try:
            rows = self.training_sheet.get_all_values()
            if len(rows) < 2:
                return []
            
            headers = rows[0]
            
            def col(name):
                try:
                    return headers.index(name)
                except ValueError:
                    return -1
            
            def get_cell(row, name, default=''):
                i = col(name)
                return str(row[i]).strip() if 0 <= i < len(row) else default
            
            def safe_int(val, default=0):
                try:
                    return int(float(val)) if val else default
                except (ValueError, TypeError):
                    return default
            
            player_id_str = str(player_id).strip()
            training = []
            
            for row_num, row in enumerate(rows[1:], start=2):
                if get_cell(row, 'Player ID') != player_id_str:
                    continue
                training.append({
                    'training_type': get_cell(row, 'Training Type'),
                    'skill_or_language': get_cell(row, 'Skill/Language'),
                    'days_spent': safe_int(get_cell(row, 'Days Spent'), 0),
                    'days_required': safe_int(get_cell(row, 'Days Required'), 100),
                    'status': get_cell(row, 'Status') or 'In Progress',
                    'row': row_num
                })
            
            return training
        except Exception as e:
            print(f"Error getting training: {e}")
            return []
    def start_training(self, player_id: str, training_type: str, skill_or_language: str, days_required: int = 100):
        """Start training for a player."""
        if not hasattr(self, 'training_sheet') or not self.training_sheet:
            return False
        
        try:
            self.training_sheet.append_row([
                str(player_id),
                training_type,
                skill_or_language,
                0,  # days_spent
                days_required,
                'In Progress'
            ])
            return True
        except Exception as e:
            print(f"Error starting training: {e}")
            return False
            
    def pause_training(self, player_id: str, skill_or_language: str) -> bool:
        """Pause training for a player."""
        if not hasattr(self, 'training_sheet') or not self.training_sheet:
            return False

        try:
            training_list = self.get_player_training(player_id)
            for training in training_list:
                if training['skill_or_language'].lower().strip() == skill_or_language.lower().strip():
                    if training['status'] != 'Complete':
                        self.training_sheet.update_cell(training['row'], 6, 'Paused')
                        return True
            return False
        except Exception as e:
            print(f"Error pausing training: {e}")
            return False
            
    def resume_training(self, player_id: str, skill_or_language: str) -> bool:
        """Resume training for a player."""
        if not hasattr(self, 'training_sheet') or not self.training_sheet:
            return False

        try:
            training_list = self.get_player_training(player_id)
            for training in training_list:
                if training['skill_or_language'].lower().strip() == skill_or_language.lower().strip():
                    if training['status'] == 'Paused':
                        self.training_sheet.update_cell(training['row'], 6, 'In Progress')
                        return True
            return False
        except Exception as e:
            print(f"Error resuming training: {e}")
            return False
    
    def update_training_progress(self, player_id: str, skill_or_language: str, days_to_add: int):
        """Update training progress for a player."""
        if not hasattr(self, 'training_sheet') or not self.training_sheet:
            return False

        try:
            training_list = self.get_player_training(player_id)
            for training in training_list:
                if training['skill_or_language'].lower().strip() == skill_or_language.lower().strip():
                    new_days = training['days_spent'] + days_to_add
                    row = training['row']
                    
                    # Check if training is complete
                    if new_days >= training['days_required']:
                        new_days = training['days_required']
                        status = 'Complete'
                    else:
                        status = 'In Progress'
                    
                    self.training_sheet.update_cell(row, 4, new_days)  # Days Spent
                    self.training_sheet.update_cell(row, 6, status)  # Status
                    return True
            return False
        except Exception as e:
            print(f"Error updating training progress: {e}")
            return False
    
    # Timekeeper methods
    def get_game_time(self) -> Optional[str]:
        """Get current in-game time."""
        if not hasattr(self, 'timekeeper_sheet') or not self.timekeeper_sheet:
            return None
        
        try:
            records = self.timekeeper_sheet.get_all_records()
            for record in records:
                if record.get('Key') == 'current_game_time':
                    value = record.get('Value', '')
                    # Return None if value is empty or whitespace
                    return value if value and value.strip() else None
            return None
        except Exception as e:
            print(f"Error getting game time: {e}")
            return None
    
    def set_game_time(self, game_time: str):
        """Set current in-game time."""
        if not hasattr(self, 'timekeeper_sheet') or not self.timekeeper_sheet:
            return False
        
        try:
            records = self.timekeeper_sheet.get_all_records()
            for idx, record in enumerate(records, start=2):
                if record.get('Key') == 'current_game_time':
                    self.timekeeper_sheet.update_cell(idx, 2, game_time)
                    return True
            # If not found, add it
            self.timekeeper_sheet.append_row(['current_game_time', game_time])
            return True
        except Exception as e:
            print(f"Error setting game time: {e}")
            return False
    
    def get_last_real_time(self) -> Optional[str]:
        """Get last recorded real time."""
        if not hasattr(self, 'timekeeper_sheet') or not self.timekeeper_sheet:
            return None
        
        try:
            records = self.timekeeper_sheet.get_all_records()
            for record in records:
                if record.get('Key') == 'last_real_time':
                    value = record.get('Value', '')
                    # Return None if value is empty or whitespace
                    return value if value and value.strip() else None
            return None
        except Exception as e:
            print(f"Error getting last real time: {e}")
            return None
    
    def set_last_real_time(self, real_time: str):
        """Set last recorded real time."""
        if not hasattr(self, 'timekeeper_sheet') or not self.timekeeper_sheet:
            return False
        
        try:
            records = self.timekeeper_sheet.get_all_records()
            for idx, record in enumerate(records, start=2):
                if record.get('Key') == 'last_real_time':
                    self.timekeeper_sheet.update_cell(idx, 2, real_time)
                    return True
            # If not found, add it
            self.timekeeper_sheet.append_row(['last_real_time', real_time])
            return True
        except Exception as e:
            print(f"Error setting last real time: {e}")
            return False
    
    # Inn methods
    def _find_inn_rows(self, player_id: str) -> List[tuple]:
        """Return (row_number, row_values) for every Inn row matching player_id.

        Compares column A as trimmed strings rather than using worksheet.find(),
        which misses IDs stored as numbers/with whitespace and behaves differently
        across gspread versions (raises vs. returns None). A miss there caused
        check_in/check_out to append duplicate rows instead of updating.
        """
        player_id_str = str(player_id).strip()
        rows = self.inn_sheet.get_all_values()
        return [
            (row_num, row)
            for row_num, row in enumerate(rows[1:], start=2)
            if row and str(row[0]).strip() == player_id_str
        ]

    def get_inn_config(self, player_id: str) -> Dict:
        """Get inn configuration for a player."""
        if not hasattr(self, 'inn_sheet') or not self.inn_sheet:
            return {'exempt': True, 'custom_cost': None}
        
        try:
            matches = self._find_inn_rows(player_id)
            if not matches:
                # Players not in the Inn sheet default to checked out (exempt)
                return {'exempt': True, 'custom_cost': None}
            
            # Use the most recent row if duplicates exist
            row_num, row_values = matches[-1]
            exempt = len(row_values) > 1 and str(row_values[1]).strip().upper() == 'TRUE'
            custom_cost = None
            if len(row_values) > 2 and row_values[2]:
                try:
                    custom_cost = int(float(row_values[2]))
                except (ValueError, TypeError):
                    custom_cost = None
            return {'exempt': exempt, 'custom_cost': custom_cost, 'row': row_num}
        except Exception as e:
            print(f"Error getting inn config: {e}")
            return {'exempt': True, 'custom_cost': None}
    def set_inn_exempt(self, player_id: str, exempt: bool):
        """Set inn exemption for a player."""
        if not hasattr(self, 'inn_sheet') or not self.inn_sheet:
            return False
        
        try:
            exempt_str = 'TRUE' if exempt else 'FALSE'
            matches = self._find_inn_rows(player_id)
            if matches:
                # Update every matching row so any existing duplicates stay consistent
                for row_num, _ in matches:
                    self.inn_sheet.update_cell(row_num, 2, exempt_str)
            else:
                self.inn_sheet.append_row([str(player_id), exempt_str, ''])
            return True
        except Exception as e:
            print(f"Error setting inn exempt: {e}")
            return False
    def set_inn_custom_cost(self, player_id: str, cost: Optional[int]):
        """Set custom inn cost for a player."""
        if not hasattr(self, 'inn_sheet') or not self.inn_sheet:
            return False
        
        try:
            matches = self._find_inn_rows(player_id)
            cost_value = str(cost) if cost is not None else ''
            if matches:
                # Update existing (all duplicates, if any)
                for row_num, _ in matches:
                    self.inn_sheet.update_cell(row_num, 3, cost_value)
            else:
                # Create new
                self.inn_sheet.append_row([str(player_id), 'FALSE', cost_value])
            return True
        except Exception as e:
            print(f"Error setting inn custom cost: {e}")
            return False
    
    def get_all_players(self) -> List[Dict]:
        """Get all players."""
        if not self.players_sheet:
            return []
        
        try:
            records = self.players_sheet.get_all_records()
            players = []
            for idx, record in enumerate(records, start=2):
                inventory = record.get('Inventory', '[]')
                if isinstance(inventory, str):
                    try:
                        inventory = json.loads(inventory) if inventory else []
                    except json.JSONDecodeError:
                        inventory = []
                
                try:
                    xp = int(record.get('Sessions', record.get('XP', 0)))
                except (ValueError, TypeError):
                    xp = 0
                
                try:
                    copper = int(record.get('Copper', 0))
                except (ValueError, TypeError):
                    copper = 0
                
                players.append({
                    'player_id': str(record.get('Player ID')),
                    'name': record.get('Name', ''),
                    'xp': xp,
                    'copper': copper,
                    'inventory': inventory,
                    'row': idx
                })
            return players
        except Exception as e:
            print(f"Error getting all players: {e}")
            return []

    def has_done_adventure(self, player_id: str, adventure_id: str) -> bool:
        """True if the player has already started claiming or finished this adventure.

        Raises AdventureLogError if the log can't be read, so callers never treat
        "couldn't check" as "not done".
        """
        sheet = getattr(self, 'adventure_log_sheet', None)
        if not sheet:
            raise AdventureLogError("AdventureLog sheet is not available")
        try:
            rows = sheet.get_all_values()
        except Exception as e:
            raise AdventureLogError(f"Could not read AdventureLog: {e}")
        for row in rows[1:]:
            if len(row) >= 3 and row[0] == str(player_id) and row[2] == adventure_id:
                return True
        return False

    def log_adventure(self, player_id: str, name: str, adventure_id: str,
                      ending: str, status: str = 'done') -> Optional[int]:
        """Append a completion row. Returns its row number, or None if it can't be told.

        Raises AdventureLogError if the row couldn't be written.
        """
        sheet = getattr(self, 'adventure_log_sheet', None)
        if not sheet:
            raise AdventureLogError("AdventureLog sheet is not available")
        try:
            result = sheet.append_row([
                str(player_id), name, adventure_id, ending,
                datetime.now().strftime('%Y-%m-%d %H:%M'), status
            ])
        except Exception as e:
            raise AdventureLogError(f"Could not write AdventureLog: {e}")
        try:
            updated_range = result.get('updates', {}).get('updatedRange', '')
            match = re.search(r'![A-Z]+(\d+)', updated_range)
            return int(match.group(1)) if match else None
        except Exception:
            return None

    def set_adventure_status(self, row: Optional[int], status: str) -> bool:
        """Update the Status cell of a log row. Returns False if it couldn't."""
        sheet = getattr(self, 'adventure_log_sheet', None)
        if not sheet or not row:
            return False
        try:
            sheet.update_cell(row, len(ADVENTURE_LOG_HEADERS), status)
            return True
        except Exception as e:
            print(f"Error updating AdventureLog status: {e}")
            return False
