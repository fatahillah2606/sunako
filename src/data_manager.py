import binascii
import os
import sqlite3

from src.encryptor import NewEncryption, OldEncryption
from src.essentials import scryptCheck, scryptHashing

#
# ========== User manager ==========
#


class UserManager:
    def __init__(self, db_path=os.path.join("db", "vault_manager.db")):
        self.db_path = db_path

        # Create an instance from class KeyManager
        self.keys = KeyManager()
        self.new_encryption = NewEncryption()

    # ========== Get availabel users ==========
    def getAvailableUsers(self):
        query = "SElECT name, username FROM users"

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")
                cursor.execute(query)

                rows = cursor.fetchall()

                result = []

                for row in rows:
                    result.append({"name": row["name"], "username": row["username"]})

                return result

        except sqlite3.Error as err:
            return f"An error occurred in the database. \nError message: {str(err)}"

    # ========== Check user availablity ==========
    def checkUsername(self, username):
        query = "SELECT username FROM users WHERE username = ?"

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")
                cursor.execute(query, (username,))

                data = cursor.fetchone()

                if data:
                    return (
                        "DUPLICATE_USERNAME",
                        409,
                        "Username is already in use. Please try another one.",
                    )
                else:
                    return "SUCCESS", 200, "Username available!"

        except sqlite3.Error as err:
            return (
                "DATABASE_ERROR",
                500,
                f"An error occurred in the database. \nError message: {str(err)}",
            )

    # ========== Register ==========
    def register(self, name, username, password):
        query = "INSERT INTO users (name, username, password_hash) VALUES (?, ?, ?)"

        try:
            # hash the password first
            hashedPassword = scryptHashing(password)

            # Insert into database
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")
                cursor.execute(query, (name, username, hashedPassword))

                user_id = cursor.lastrowid
                conn.commit()

            # Return the data
            userData = {"user_id": user_id, "name": name, "username": username}

            return userData

        except sqlite3.Error as err:
            return f"An error occurred in the database. \nError message: {str(err)}"

    # ========== Authentication ==========
    def authenticate(self, username, password):
        query = "SELECT * FROM users WHERE username = ?"

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")
                cursor.execute(query, (username,))
                userdata = cursor.fetchone()

                if userdata:
                    # Check the password
                    valid = scryptCheck(password, userdata["password_hash"])

                    if valid:
                        return "SUCCESS", 200, userdata
                    else:
                        return (
                            "INCORRECT_PASSWORD",
                            403,
                            "Incorrect password. Please try again.",
                        )

                # If username not found
                else:
                    return (
                        "USERNAME_NOT_FOUND",
                        404,
                        "Username is unavailable. Try refreshing the page or restarting the program.",
                    )

        except sqlite3.Error as err:
            return (
                "DATABASE_ERROR",
                500,
                f"An error occurred in the database. \nError message: {str(err)}",
            )

    # ========== Update profile ==========
    def updateProfile(self, user_id, updates):
        try:
            if not updates:
                return "BAD_REQUEST", 400, "No data provided."

            # Make a dynamic query
            set_clause = ", ".join([f"{column} = ?" for column in updates.keys()])
            values = list(updates.values())
            values.append(user_id)
            query = f"UPDATE users SET {set_clause} WHERE user_id = ?"

            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")
                cursor.execute(query, values)

                conn.commit()

            return "SUCCESS", 200, "Profile successfully updated."

        except sqlite3.Error as err:
            return (
                "DATABASE_ERROR",
                500,
                f"An error occurred in the database. \nError message: {str(err)}",
            )

    # ========== update password ==========
    def updateProfilePassword(
        self, current_password, new_password, retype_password, username
    ):
        try:
            # Get all keys made by user
            keyList = []

            # Verify the old password first
            status, code, result = self.authenticate(username, current_password)
            if code != 200:
                return (
                    "INCORRECT_PASSWORD",
                    403,
                    "Incorrect password. Please try again.",
                )

            # Check if password match
            if new_password != retype_password:
                return (
                    "PASSWORDS_DO_NOT_MATCH",
                    403,
                    "The passwords do not match, please try again.",
                )

            # Now proceed to update the password
            with sqlite3.connect(self.db_path) as conn:
                query = "SELECT * FROM keys WHERE user_id = ?"

                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")

                cursor.execute(query, (result["user_id"],))
                rows = cursor.fetchall()

                if rows:
                    for row in rows:
                        keyFromDb = binascii.hexlify(
                            row["key_iv"] + row["encrypted_key"]
                        ).decode()
                        keyFromDb = binascii.unhexlify(keyFromDb)

                        # get valid key
                        validKey = self.new_encryption.get_valid_key(current_password)

                        # Decrypt the key
                        decryptedKey = self.new_encryption.decrypt_aes(
                            keyFromDb, validKey["encoded_key"]
                        )

                        keyList.append({"key_id": row["key_id"], "key": decryptedKey})

            # Proceed to change the password
            with sqlite3.connect(self.db_path) as conn:
                query = "UPDATE users SET password_hash = ? WHERE user_id = ?"

                hashedPw = scryptHashing(new_password)

                # Save to database
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")
                cursor.execute(query, (hashedPw, result["user_id"]))
                conn.commit()

            # Re-encrypt the keys
            if keyList:
                for eachKey in keyList:
                    with sqlite3.connect(self.db_path) as conn:
                        query = "UPDATE keys SET encrypted_key = ?, key_iv = ? WHERE key_id = ? AND user_id = ?"

                        master_key = self.new_encryption.get_valid_key(new_password)
                        key_iv, encrypted_key = self.new_encryption.encrypt_aes(
                            eachKey["key"], master_key["encoded_key"]
                        )

                        cursor = conn.cursor()
                        cursor.execute("PRAGMA foreign_keys = ON;")
                        cursor.execute(
                            query,
                            (
                                encrypted_key,
                                key_iv,
                                eachKey["key_id"],
                                result["user_id"],
                            ),
                        )

                        conn.commit()

            return "SUCCESS", 200, "Password changed."

        except sqlite3.Error as err:
            return (
                "DATABASE_ERROR",
                500,
                f"An error occurred in the database. \nError message: {str(err)}",
            )

    # ========== Import data ==========
    # Key importing
    def import_keys(self, dataSheet, user_id, master_key):
        query = "INSERT INTO keys (user_id, key_name, encrypted_key, key_iv) VALUES (?, ?, ?, ?)"

        try:
            # Serialize the data
            keyName = dataSheet["key_name"]
            theKey = dataSheet["encryption_key"]

            # Encrypt the key
            master_key = self.new_encryption.get_valid_key(master_key)
            key_iv, encrypted_key = self.new_encryption.encrypt_aes(
                theKey, master_key["encoded_key"]
            )

            # Insert into db
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")
                cursor.execute(query, (user_id, keyName, encrypted_key, key_iv))

                key_id = cursor.lastrowid
                conn.commit()

                return "SUCCESS", 200, key_id

        except sqlite3.Error as err:
            return (
                "DATABASE_ERROR",
                500,
                f"An error occurred in the database. \nError message: {str(err)}",
            )

    # Account importing
    def import_accounts(self, dataSheet, selectedKeyId, user_id, session_key):
        query = "INSERT INTO passwords (user_id, key_id, service_url, service_name, username_account, username_iv, encrypted_password, password_iv, service_notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"

        try:
            # Serialize data
            serviceUrl = dataSheet["url"]
            serviceName = dataSheet["name"]
            username = dataSheet["username"]
            password = dataSheet["password"]
            serviceNotes = dataSheet["note"]

            # Validate selected key
            selected_key = self.keys.get_user_key(selectedKeyId, user_id, session_key)
            valid_selected_key = self.new_encryption.get_valid_key(
                selected_key["encryption_key"]
            )

            # Encrypt the password with selected key
            username_iv, encrypted_username = self.new_encryption.encrypt_aes(
                username, valid_selected_key["encoded_key"]
            )

            # Encrypt the password with selected key
            password_iv, encrypted_password = self.new_encryption.encrypt_aes(
                password, valid_selected_key["encoded_key"]
            )

            # insert into db
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")
                cursor.execute(
                    query,
                    (
                        user_id,
                        selectedKeyId,
                        serviceUrl,
                        serviceName,
                        encrypted_username,
                        username_iv,
                        encrypted_password,
                        password_iv,
                        serviceNotes,
                    ),
                )

                conn.commit()

            return "SUCCESS", 200, "Successfully imported account."

        except sqlite3.Error as err:
            return (
                "DATABASE_ERROR",
                500,
                f"An error occurred in the database. \nError message: {str(err)}",
            )

    # ========== Export data ==========
    def user_saved_keys(self, user_id, key):
        query = "SELECT * FROM keys WHERE user_id = ?"

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")

                cursor.execute(query, (user_id,))

                rows = cursor.fetchall()

                result = []

                for row in rows:
                    # Combine iv + encrypted_key and unhexlify
                    key_from_db = binascii.hexlify(
                        row["key_iv"] + row["encrypted_key"]
                    ).decode()
                    key_from_db = binascii.unhexlify(key_from_db)

                    # Get valid key
                    valid_key = self.new_encryption.get_valid_key(key)

                    # Decrypt key
                    decrypted_key = self.new_encryption.decrypt_aes(
                        key_from_db, valid_key["encoded_key"]
                    )

                    result.append(
                        {
                            "key_id": row["key_id"],
                            "key_name": row["key_name"],
                            "encryption_key": decrypted_key,
                        }
                    )

                return result

        except sqlite3.Error as err:
            return f"An error occurred in the database. \nError message: {str(err)}"

    def user_saved_accounts(self, user_id, key):
        try:
            query = "SELECT * FROM passwords WHERE user_id = ?"

            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")

                cursor.execute(query, (user_id,))

                rows = cursor.fetchall()

                result = []

                for row in rows:
                    # Get valid key
                    passwordKey = self.keys.get_user_key(row["key_id"], user_id, key)
                    valid_key = self.new_encryption.get_valid_key(
                        passwordKey["encryption_key"]
                    )

                    # For username
                    # Combine iv + encrypted username and unhexlify
                    username_from_db = binascii.hexlify(
                        row["username_iv"] + row["username_account"]
                    ).decode()
                    username_from_db = binascii.unhexlify(username_from_db)

                    # Decrypt username
                    decrypted_username = self.new_encryption.decrypt_aes(
                        username_from_db, valid_key["encoded_key"]
                    )

                    # For password
                    # Combine iv + encrypted password and unhexlify
                    password_from_db = binascii.hexlify(
                        row["password_iv"] + row["encrypted_password"]
                    ).decode()
                    password_from_db = binascii.unhexlify(password_from_db)

                    # Decrypt password
                    decrypted_password = self.new_encryption.decrypt_aes(
                        password_from_db, valid_key["encoded_key"]
                    )

                    result.append(
                        {
                            "password_id": row["password_id"],
                            "key_id": row["key_id"],
                            "name": row["service_name"],
                            "url": row["service_url"],
                            "username": decrypted_username,
                            "password": decrypted_password,
                            "note": row["service_notes"],
                        }
                    )

                return result

        except sqlite3.Error as err:
            return (f"An error occurred in the database. \nError message: {str(err)}",)

    # ========== Delete profile ==========
    def deleteProfile(self, user_id):
        try:
            query = "DELETE FROM users WHERE user_id = ?"

            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")

                cursor.execute(query, (user_id,))

                # It's already deleted?
                if cursor.rowcount == 0:
                    return (
                        "SUCCESS",
                        200,
                        "The profile is not available or may have been deleted previously.",
                    )

                conn.commit()
                return "SUCCESS", 200, "Profile deleted."

        except sqlite3.Error as err:
            return (
                "DATABASE_ERROR",
                500,
                f"An error occurred in the database. \nError message: {str(err)}",
            )


#
# ========== Key manager ==========
#


class KeyManager:
    def __init__(self, db_path=os.path.join("db", "vault_manager.db")):
        self.db_path = db_path
        self.new_encryption = NewEncryption()

    # ========== Get all user key ==========
    def get_user_key_all(self, user_id, master_key):
        query = "SELECT * FROM keys WHERE user_id = ?"

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")

                cursor.execute(query, (user_id,))

                rows = cursor.fetchall()

                # Add master key at the beginning of the list
                result = [{"key_name": "master_key", "encryption_key": master_key}]

                for row in rows:
                    # Combine iv + encrypted_key and unhexlify
                    key_from_db = binascii.hexlify(
                        row["key_iv"] + row["encrypted_key"]
                    ).decode()
                    key_from_db = binascii.unhexlify(key_from_db)

                    # Get valid key
                    valid_key = self.new_encryption.get_valid_key(master_key)

                    # Decrypt key
                    decrypted_key = self.new_encryption.decrypt_aes(
                        key_from_db, valid_key["encoded_key"]
                    )

                    result.append(
                        {
                            "key_id": row["key_id"],
                            "user_id": row["user_id"],
                            "key_name": row["key_name"],
                            "encryption_key": decrypted_key,
                        }
                    )

                return result

        except sqlite3.Error as err:
            return f"An error occurred in the database. \nError message: {str(err)}"

    # ========== Get user key ==========
    def get_user_key(self, key_id, user_id, master_key):
        query = "SELECT * FROM keys WHERE key_id = ? AND user_id = ?"

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")

                cursor.execute(query, (key_id, user_id))

                key = cursor.fetchone()

                result = {}

                if key:
                    # Combine iv + encrypted_key and unhexlify
                    key_from_db = binascii.hexlify(
                        key["key_iv"] + key["encrypted_key"]
                    ).decode()
                    key_from_db = binascii.unhexlify(key_from_db)

                    # Get valid key
                    valid_key = self.new_encryption.get_valid_key(master_key)

                    # Decrypt key
                    decrypted_key = self.new_encryption.decrypt_aes(
                        key_from_db, valid_key["encoded_key"]
                    )

                    result = {
                        "key_id": key["key_id"],
                        "user_id": key["user_id"],
                        "key_name": key["key_name"],
                        "encryption_key": decrypted_key,
                    }

                return result

        except sqlite3.Error as err:
            return f"An error occurred in the database. \nError message: {str(err)}"

    # ========== Create key ==========
    def create_user_key(self, keyName, theKey, user_id, session_key):
        query = "INSERT INTO keys (user_id, key_name, encrypted_key, key_iv) VALUES (?, ?, ?, ?)"

        try:
            # Encrypt the key
            master_key = self.new_encryption.get_valid_key(session_key)
            key_iv, encrypted_key = self.new_encryption.encrypt_aes(
                theKey, master_key["encoded_key"]
            )

            # Insert into db
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")
                cursor.execute(query, (user_id, keyName, encrypted_key, key_iv))

                conn.commit()

                return "SUCCESS", 200, f"Successfully added key: {keyName}"

        except sqlite3.Error as err:
            return (
                "DATABASE_ERROR",
                500,
                f"An error occurred in the database. \nError message: {str(err)}",
            )

    # ========== Edit key ==========
    def edit_user_key(self, key_id, keyName, theKey, user_id, session_key):
        try:
            # Get the current key first
            currentKey = self.get_user_key(key_id, user_id, session_key)

            # Get all user passwords releted to the key
            passwordList = []

            with sqlite3.connect(self.db_path) as conn:
                query = "SELECT * FROM passwords WHERE key_id = ? AND user_id = ?"

                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")

                cursor.execute(query, (key_id, user_id))
                rows = cursor.fetchall()

                if rows:
                    for row in rows:
                        # Get valid key
                        valid_key = self.new_encryption.get_valid_key(
                            currentKey["encryption_key"]
                        )

                        # For username
                        # Combine iv + encrypted username and unhexlify
                        username_from_db = binascii.hexlify(
                            row["username_iv"] + row["username_account"]
                        ).decode()
                        username_from_db = binascii.unhexlify(username_from_db)

                        # Decrypt password
                        decrypted_username = self.new_encryption.decrypt_aes(
                            username_from_db, valid_key["encoded_key"]
                        )

                        # For password
                        # Combine iv + encrypted password and unhexlify
                        password_from_db = binascii.hexlify(
                            row["password_iv"] + row["encrypted_password"]
                        ).decode()
                        password_from_db = binascii.unhexlify(password_from_db)

                        # Decrypt password
                        decrypted_password = self.new_encryption.decrypt_aes(
                            password_from_db, valid_key["encoded_key"]
                        )

                        passwordList.append(
                            {
                                "password_id": row["password_id"],
                                "username": decrypted_username,
                                "password": decrypted_password,
                            }
                        )

            # Now change the key
            newKey = ""

            with sqlite3.connect(self.db_path) as conn:
                query = "UPDATE keys SET key_name = ?, encrypted_key = ?, key_iv = ? WHERE key_id = ?"

                master_key = self.new_encryption.get_valid_key(session_key)
                key_iv, encrypted_key = self.new_encryption.encrypt_aes(
                    theKey, master_key["encoded_key"]
                )

                # Save to newKey
                newKey = binascii.hexlify(key_iv + encrypted_key).decode()
                newKey = binascii.unhexlify(newKey)

                # Save new key to database
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")
                cursor.execute(query, (keyName, encrypted_key, key_iv, key_id))

                conn.commit()

            # Re-encrypt related password
            if passwordList:
                for eachPassword in passwordList:
                    with sqlite3.connect(self.db_path) as conn:
                        query = "UPDATE passwords SET username_account = ?, username_iv = ?, encrypted_password = ?, password_iv = ? WHERE password_id = ?"

                        # Decrypt the key first
                        master_key = self.new_encryption.get_valid_key(session_key)
                        decrypted_key = self.new_encryption.decrypt_aes(
                            newKey, master_key["encoded_key"]
                        )

                        # Get valid key
                        validate_key = self.new_encryption.get_valid_key(decrypted_key)

                        # Encrypt the username
                        username_iv, encrypted_username = (
                            self.new_encryption.encrypt_aes(
                                eachPassword["username"], validate_key["encoded_key"]
                            )
                        )

                        # Encrypt the password
                        password_iv, encrypted_password = (
                            self.new_encryption.encrypt_aes(
                                eachPassword["password"], validate_key["encoded_key"]
                            )
                        )

                        # Insert the re-encrypted passwords
                        cursor = conn.cursor()
                        cursor.execute("PRAGMA foreign_keys = ON;")
                        cursor.execute(
                            query,
                            (
                                encrypted_username,
                                username_iv,
                                encrypted_password,
                                password_iv,
                                eachPassword["password_id"],
                            ),
                        )

                        conn.commit()

            return "SUCCESS", 200, f"{keyName} edited."

        except sqlite3.Error as err:
            return (
                "DATABASE_ERROR",
                500,
                f"An error occurred in the database. \nError message: {str(err)}",
            )

    # ========== Delete key ==========
    def delete_user_key(self, key_id):
        query = "DELETE FROM keys WHERE key_id = ?"

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")

                cursor.execute(query, (key_id,))

                # It's already deleted?
                if cursor.rowcount == 0:
                    return (
                        "SUCCESS",
                        200,
                        "The key is not available or may have been deleted previously.",
                    )

                conn.commit()
                return "SUCCESS", 200, "Key deleted."

        except sqlite3.Error as err:
            return (
                "DATABASE_ERROR",
                500,
                f"An error occurred in the database. \nError message: {str(err)}",
            )


#
# ========== Password manager ==========
#


class PasswordManager:
    def __init__(self, db_path=os.path.join("db", "vault_manager.db")):
        self.db_path = db_path

        # Create an instance from class KeyManager
        self.keys = KeyManager()
        self.new_encryption = NewEncryption()

    # ========== Get all user passwords ==========
    def get_user_password_all(self, user_id, master_key):
        query = "SELECT * FROM passwords WHERE user_id = ?"

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")

                cursor.execute(query, (user_id,))

                rows = cursor.fetchall()

                result = []

                for row in rows:
                    # Get valid key
                    passwordKey = self.keys.get_user_key(
                        row["key_id"], user_id, master_key
                    )

                    result.append(
                        {
                            "password_id": row["password_id"],
                            "user_id": row["user_id"],
                            "key_id": row["key_id"],
                            "key_name": passwordKey["key_name"],
                            "service_name": row["service_name"],
                        }
                    )

                return result

        except sqlite3.Error as err:
            return f"An error occurred in the database. \nError message: {str(err)}"

    # ========== Get user password ==========
    def get_user_password(self, password_id, user_id, master_key):
        query = "SELECT * FROM passwords WHERE password_id = ? AND user_id = ?"

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")

                cursor.execute(query, (password_id, user_id))

                password = cursor.fetchone()

                result = {}

                if password:
                    # Get valid key
                    passwordKey = self.keys.get_user_key(
                        password["key_id"], user_id, master_key
                    )
                    valid_key = self.new_encryption.get_valid_key(
                        passwordKey["encryption_key"]
                    )

                    # For username
                    # Combine iv + encrypted username and unhexlify
                    username_from_db = binascii.hexlify(
                        password["username_iv"] + password["username_account"]
                    ).decode()
                    username_from_db = binascii.unhexlify(username_from_db)

                    # Decrypt username
                    decrypted_username = self.new_encryption.decrypt_aes(
                        username_from_db, valid_key["encoded_key"]
                    )

                    # For password
                    # Combine iv + encrypted password and unhexlify
                    password_from_db = binascii.hexlify(
                        password["password_iv"] + password["encrypted_password"]
                    ).decode()
                    password_from_db = binascii.unhexlify(password_from_db)

                    # Decrypt password
                    decrypted_password = self.new_encryption.decrypt_aes(
                        password_from_db, valid_key["encoded_key"]
                    )

                    # Prevent material-web error: length undefined
                    service_url = (
                        password["service_url"] if password["service_url"] else ""
                    )
                    service_notes = (
                        password["service_notes"] if password["service_notes"] else ""
                    )

                    result = {
                        "password_id": password["password_id"],
                        "user_id": password["user_id"],
                        "key_id": password["key_id"],
                        "service_url": service_url,
                        "service_name": password["service_name"],
                        "username_account": decrypted_username,
                        "decrypted_password": decrypted_password,
                        "service_note": service_notes,
                    }

                return result

        except sqlite3.Error as err:
            return f"An error occurred in the database. \nError message: {str(err)}"

    # ========== Create password ==========
    def create_user_password(
        self,
        serviceUrl,
        serviceName,
        username,
        password,
        serviceNotes,
        selectedKeyId,
        user_id,
        session_key,
    ):
        query = "INSERT INTO passwords (user_id, key_id, service_url, service_name, username_account, username_iv, encrypted_password, password_iv, service_notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"

        try:
            # Get valid key
            selected_key = self.keys.get_user_key(selectedKeyId, user_id, session_key)
            valid_selected_key = self.new_encryption.get_valid_key(
                selected_key["encryption_key"]
            )

            # Encrypt the username with selected key
            username_iv, encrypted_username = self.new_encryption.encrypt_aes(
                username, valid_selected_key["encoded_key"]
            )

            # Encrypt the password with selected key
            password_iv, encrypted_password = self.new_encryption.encrypt_aes(
                password, valid_selected_key["encoded_key"]
            )

            # insert into db
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")
                cursor.execute(
                    query,
                    (
                        user_id,
                        selectedKeyId,
                        serviceUrl,
                        serviceName,
                        encrypted_username,
                        username_iv,
                        encrypted_password,
                        password_iv,
                        serviceNotes,
                    ),
                )

                conn.commit()

                return "SUCCESS", 200, f"Successfully added password: {serviceName}"

        except sqlite3.Error as err:
            return (
                "DATABASE_ERROR",
                500,
                f"An error occurred in the database. \nError message: {str(err)}",
            )

    # ========== Edit password ==========
    def edit_user_password(
        self,
        serviceUrl,
        serviceName,
        username,
        password,
        serviceNotes,
        selectedKeyId,
        user_id,
        session_key,
        password_id,
    ):
        query = "UPDATE passwords SET key_id = ?, service_url = ?, service_name = ?, username_account = ?, username_iv = ?, encrypted_password = ?, password_iv = ?, service_notes = ? WHERE password_id = ?"

        try:
            # Get valid key
            selected_key = self.keys.get_user_key(selectedKeyId, user_id, session_key)
            valid_selected_key = self.new_encryption.get_valid_key(
                selected_key["encryption_key"]
            )

            # Encrypt the username with selected key
            username_iv, encrypted_username = self.new_encryption.encrypt_aes(
                username, valid_selected_key["encoded_key"]
            )

            # Encrypt the password with selected key
            password_iv, encrypted_password = self.new_encryption.encrypt_aes(
                password, valid_selected_key["encoded_key"]
            )

            # Insert into db
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")
                cursor.execute(
                    query,
                    (
                        selectedKeyId,
                        serviceUrl,
                        serviceName,
                        encrypted_username,
                        username_iv,
                        encrypted_password,
                        password_iv,
                        serviceNotes,
                        password_id,
                    ),
                )

                conn.commit()

                return "SUCCESS", 200, f"{serviceName} edited."

        except sqlite3.Error as err:
            return (
                "DATABASE_ERROR",
                500,
                f"An error occurred in the database. \nError message: {str(err)}",
            )

    # ========== Delete password ==========
    def delete_user_password(self, password_id):
        query = "DELETE FROM passwords WHERE password_id = ?"

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")

                cursor.execute(query, (password_id,))

                # It's already deleted?
                if cursor.rowcount == 0:
                    return (
                        "SUCCESS",
                        200,
                        "The password is not available or may have been deleted previously.",
                    )

                conn.commit()
                return "SUCCESS", 200, "Password deleted."

        except sqlite3.Error as err:
            return (
                "DATABASE_ERROR",
                500,
                f"An error occurred in the database. \nError message: {str(err)}",
            )


#
# ========== Recovery ==========
#
class Recovery:
    def __init__(self, old_db_path=os.path.join("db", "old_vault_manager.db")):
        self.db_path = old_db_path
        self.user_manager = UserManager(old_db_path)
        self.old_encryption = OldEncryption()

    # ========== Check if there was a user in old database ==========
    def check_old_users(self):
        if os.path.exists(self.db_path):
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                query = "SELECT EXISTS(SELECT 1 FROM users LIMIT 1);"
                cursor.execute(query)
                result = cursor.fetchone()[0]

                return bool(result)

    def getRecoverableAccounts(self):
        return self.user_manager.getAvailableUsers()

    # ========== Get user information ==========
    def get_user_information(self, username):
        query = "SELECT * FROM users WHERE username = ?"

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")
                cursor.execute(query, (username,))

                data = cursor.fetchone()
                result = {}

                if data:
                    result = {
                        "user_id": data["user_id"],
                        "name": data["name"],
                        "username": data["username"],
                    }

                    return result

                else:
                    return "Account not found"

        except sqlite3.Error as err:
            return f"An error occurred in the database. \nError message: {str(err)}"

    # ========== Delete old user account ==========
    def delete_old_account(self, user_id):
        return self.user_manager.deleteProfile(user_id)

    # ========== Get all key from old db ==========
    def user_saved_keys(self, user_id, master_key):
        query = "SELECT * FROM keys WHERE user_id = ?"

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")

                cursor.execute(query, (user_id,))

                rows = cursor.fetchall()

                result = []

                for row in rows:
                    # Try to decrypt the key
                    try:
                        key_from_db = binascii.hexlify(
                            row["iv"] + row["encrypted_key"]
                        ).decode()
                        key_from_db = binascii.unhexlify(key_from_db)

                        valid_key = self.old_encryption.get_valid_key(master_key)

                        decrypted_key = self.old_encryption.decrypt_aes(
                            key_from_db, valid_key["encoded_key"]
                        )

                        result.append(
                            {
                                "key_id": row["key_id"],
                                "key_name": row["key_name"],
                                "encryption_key": decrypted_key,
                            }
                        )
                    except Exception:
                        return (
                            "INCORRECT_PASSWORD",
                            403,
                            "Decryption failed due to incorrect password. Please try again.",
                        )

                return "SUCCESS", 200, result

        except sqlite3.Error as err:
            return (
                "DATABASE_ERROR",
                500,
                f"An error occurred in the database, \nError message: {str(err)}",
            )

    # ========== Get key from old db ==========
    def get_user_key(self, key_id, user_id, master_key):
        query = "SELECT * FROM keys WHERE key_id = ? AND user_id = ?"

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")

                cursor.execute(query, (key_id, user_id))

                key = cursor.fetchone()

                result = {}

                if key:
                    key_from_db = binascii.hexlify(
                        key["iv"] + key["encrypted_key"]
                    ).decode()
                    key_from_db = binascii.unhexlify(key_from_db)

                    valid_key = self.old_encryption.get_valid_key(master_key)

                    decrypted_key = self.old_encryption.decrypt_aes(
                        key_from_db, valid_key["encoded_key"]
                    )

                    result = {
                        "key_id": key["key_id"],
                        "user_id": key["user_id"],
                        "key_name": key["key_name"],
                        "encryption_key": decrypted_key,
                    }

            return result

        except sqlite3.Error as err:
            return f"An error occurred in the database. \nError message: {str(err)}"

    # ========== Get all password from old db ==========
    def user_saved_accounts(self, user_id, master_key):
        try:
            query = "SELECT * FROM passwords WHERE user_id = ?"

            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = ON;")

                cursor.execute(query, (user_id,))

                rows = cursor.fetchall()

                result = []

                for row in rows:
                    passwordKey = self.get_user_key(row["key_id"], user_id, master_key)
                    valid_key = self.old_encryption.get_valid_key(
                        passwordKey["encryption_key"]
                    )

                    password_from_db = binascii.hexlify(
                        row["iv"] + row["encrypted_password"]
                    ).decode()
                    password_from_db = binascii.unhexlify(password_from_db)

                    decrypted_password = self.old_encryption.decrypt_aes(
                        password_from_db, valid_key["encoded_key"]
                    )

                    service_url = (
                        row["service_url"] if "service_url" in row.keys() else ""
                    )
                    service_note = (
                        row["service_notes"] if "service_notes" in row.keys() else ""
                    )

                    result.append(
                        {
                            "password_id": row["password_id"],
                            "key_id": row["key_id"],
                            "name": row["service_name"],
                            "url": service_url,
                            "username": row["username_account"],
                            "password": decrypted_password,
                            "note": service_note,
                        }
                    )

                return result

        except sqlite3.Error as err:
            return (f"An error occurred in the database. \nError message: {str(err)}",)
