import base64
import json
from flask import jsonify
import requests
import win32api
import uuid
import os
import datetime
import time
from dateutil.relativedelta import relativedelta
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend
import psutil

class License:

    hddSerialNumber = ""
    encrypt_key = 'AA0SRW7rSgOtqz2GsGf8HYYrYj10pSVJ'
    filePath = ""
    license_type_checker = "fix"
    license_check_gap = datetime.timedelta(hours=24)

    def __init__(self, rootPath):
        self.filePath = rootPath

    def returnLicenseType(self):
        return self.license_type_checker
    
    def setLicenseType(self,licensetype):    
        if (licensetype == "fix"):
            self.license_type_checker = "fix"
        elif (licensetype == "rental"):
            self.license_type_checker = "rental"
        else:
            print("You sent an invalid license type. The defaul will be fix")            
            self.license_type_checker = "fix"

    def pad(self,message):
        if (len(message)> 0):
            # PKCS7 padding
            padding_length = 16 - (len(message) % 16)
            padding = chr(padding_length) * padding_length
            return message + padding
        else:
            return "0000000000000000"

    def unpad(self,message):

        if (len(message)> 0):
            padding_length = ord(message[-1])
            return message[:-padding_length]
        else:
            return "0000000000000000"

    def encrypt_message(self, message, key):
        iv = b'\x00' * 16  # Fixed IV for CBC mode
        cipher = Cipher(algorithms.AES(key.encode('latin1')), modes.CBC(iv), backend=default_backend())
        encryptor = cipher.encryptor()
        padded_message = self.pad(message)
        ciphertext = encryptor.update(padded_message.encode('latin1')) + encryptor.finalize()
        encrypted_result = base64.b64encode(ciphertext).decode('latin1')
        encrypted_result = encrypted_result.replace('/', '$')
        return encrypted_result

    def decrypt_message(self, ciphertext):
        textReplaced = ciphertext.replace('$', '/')
        iv = b'\x00' * 16  # Fixed IV for CBC mode
        cipher = Cipher(algorithms.AES(self.encrypt_key.encode('latin1')), modes.CBC(iv), backend=default_backend())
        decryptor = cipher.decryptor()
        try:
            ciphertext_bytes = base64.b64decode(textReplaced.encode('latin1'))
        except Exception as error:
            # handle the exception
            print("An exception occurred:", error)
        try:
            padded_message = decryptor.update(ciphertext_bytes) + decryptor.finalize()
            return self.unpad(padded_message.decode('latin1'))
        except:
            return 'error'

    def checkLicenseFunction(self):
        try:
            # Seleciona o nome do arquivo de licença baseado no tipo verificador
            if self.license_type_checker == "rental":
                return self.requestRentPortal()
            else:
                license_name = "IPXCopilot.lic"
                license_path = os.path.join(self.filePath, license_name)

                require_path = os.path.join(self.filePath, "RequireCopilot.lic")
                if not os.path.exists(require_path):
                    self.generateRequestFile()

                if not os.path.exists(license_path):
                    return False, "License file not found."

                # Lê e decripta o conteúdo do arquivo de licença
                with open(license_path, 'r') as lic_file:
                    encrypted_license = lic_file.read()
                decrypted_license = self.decrypt_message(encrypted_license)

                # Espera-se que a licença tenha o seguinte formato:
                # [license_hdd, license_mac, license_type, (license_creation), (license_expiration)]
                license_parts = decrypted_license.split('@')
                if len(license_parts) < 3:
                    return False, "Invalid license format."

                license_hdd = license_parts[0]
                license_mac = license_parts[1]
                license_type = license_parts[2].lower()  # Deve ser "demo" ou "official"

                # Validação do MAC: obtém o MAC da máquina atual
                machine_mac = self.macAddress()
                if license_mac.strip().upper() != machine_mac.strip().upper():
                    return False, "The license MAC does not match the MAC of this machine."
                machine_hdd = self.hddSerial()
                if license_hdd != machine_hdd[1]:
                    return False, "The license HDD does not match the HDD of this machine."

                now = datetime.datetime.now()

                if license_type == "demo":
                    # Licença demo precisa conter data de início e data de expiração
                    if len(license_parts) < 5:
                        return False, "Demo license requires start and expiration date."
                    license_creation_str = license_parts[3]
                    license_expiration_str = license_parts[4]
                    date_format = "%m-%d-%Y %H:%M:%S"
                    try:
                        license_creation = datetime.datetime.strptime(license_creation_str, date_format)
                        license_expiration = datetime.datetime.strptime(license_expiration_str, date_format)
                    except ValueError as ve:
                        return False, f"Error in date format: {ve}"

                    if license_creation <= now <= license_expiration:
                        days_left = (license_expiration - now).days
                        status_message = f"Valid demo license. Remaining days: {days_left}"
                    else:
                        return False, "Demo license expired."

                elif license_type == "official":
                    # Licença oficial não expira
                    status_message = "Valid official license."
                else:
                    return False, "Unknown license type."

                return True, status_message

        except Exception as e:
            return False, f"Error checking license: {str(e)}"

    def decryptRequireLicense(self,encrypted_lic):
        padded_message = self.decrypt_message(encrypted_lic)
        return padded_message

    def generateRequestFile(self):
        encMessage = self.generateRequireNumber()
        directory_path = self.filePath
        file_path = os.path.join(directory_path, "RequireCopilot.lic")

        # Verifica se o diretório existe, senão cria
        if not os.path.exists(directory_path):
            os.makedirs(directory_path)

        # Agora, o diretório deve existir, podemos criar ou abrir o arquivo
        with open(file_path, 'w') as request_file:
            request_file.write(encMessage)

        return encMessage
    
    def generateRequireNumber(self):
        computer_macAddress = self.macAddress()
        hddSerialNumber = self.hddSerial()
        request_serial = computer_macAddress + "@" + str(hddSerialNumber[1]) #serials[0]
        encMessage = self.encrypt_message(request_serial, self.encrypt_key)
        return encMessage

    def hddSerial(self):
        hddSerialNumber = str(win32api.GetVolumeInformation("C:\\"))
        hddSerialNumber = hddSerialNumber.split(',')
        return hddSerialNumber

    def macAddress(self):
        # computer_macAddress = ':'.join(['{:02x}'.format((uuid.getnode() >> element) & 0xff) for element in range(0,8*6,8)][::-1])
        # return computer_macAddress
        for interface, addresses in psutil.net_if_addrs().items():
            for address in addresses:
                if address.family == psutil.AF_LINK:
                    return address.address.replace('-', ':').lower()

    def generateOfficialLicense(self, hashfile):

        selected_hash = hashfile
        # license_line_encoded = str.encode(selected_hash)
        decode_require_license = self.decrypt_message(selected_hash)
        decode_require_license = decode_require_license.split('@')
        require_license_mac = decode_require_license[0]
        require_license_hdd = decode_require_license[1]
        # print(require_license_mac)
        # print(require_license_hdd)

        license =  require_license_hdd + "@" + require_license_mac + "@" + "official"

        license = self.encrypt_message(license,self.encrypt_key)
        # license = license.decode('utf-8')
        print(license)
        
        file_path = self.filePath + "IPXCopilot.lic"
        if os.path.isdir(self.filePath):
            request_file = open(file_path, 'w+')
            request_file.write(license)
            request_file.close()
            print("License OK!")
        else:
            request_file = open(file_path, 'w+')
            request_file.write(license)
            request_file.close()
            print("License OK!")

    def generateDemoLicense(self, hashfile, months):

        
        global encrypt_key
        
        selected_hash = hashfile

        license_line_encoded =selected_hash
        decode_require_license = self.decrypt_message(license_line_encoded)
        decode_require_license = decode_require_license.split('@')
        require_license_mac = decode_require_license[0]
        require_license_hdd = decode_require_license[1]
        # print(require_license_mac)
        # print(require_license_hdd)

        if months >= 2:
            months = 2
        else:
            months = 1

        startDate = datetime.datetime.now()
        endDate = startDate + relativedelta(months=months)

        startDate = startDate.strftime("%m-%d-%Y %H:%M:%S")
        endDate = endDate.strftime("%m-%d-%Y %H:%M:%S")

        print("Start Date: ", startDate)
        print("End Date: ", endDate)

        #########################

        license =  require_license_hdd + "@" + require_license_mac + "@"+ "demo" + "@" + startDate + "@" + endDate

        print("License:", license)

        license = self.encrypt_message(license,self.encrypt_key)
        # license = license.decode('utf-8')

        file_path = self.filePath + "IPXCopilot.lic"
        try:
            if os.path.isdir(self.filePath):
                request_file = open(file_path, 'w+')
                request_file.write(license)
                request_file.close()
                print("License OK!")
            else:
                request_file = open(file_path, 'w+')
                request_file.write(license)
                request_file.close()
                print("License OK!")
        except:
            print("Error during lic generation")
            print("Check if the filePath exists")

    def requestRentPortal(self):

        requestnumber = self.generateRequireNumber()

        server_url = f"https://us-central1-ipx-license-portal.cloudfunctions.net/getIPXCopilotLics/{requestnumber}?password=3fP4FbwDG7Pij7d50LbZgSPlu0pleE"

        rent_server_response = None
        try:
            rent_server_response = requests.get(server_url,timeout=60)
        except Exception as e:
            print("error",e)

        if rent_server_response == None:
            status_code = 500
        else:            
            status_code = rent_server_response.status_code

        if status_code == 200:
            license_json = json.loads(rent_server_response.content)
            status = True if license_json["status"] and license_json["status_customer"] else False

            conditions = (license_json["status"], license_json["status_customer"])
            messages = {
                (True, True): "Valid rental license",
                (True, False): "Invalid rental license, deactivated customer",
                (False, True): "Invalid rental license, deactivated machine",
                (False, False): "Invalid rental license, deactivated machine and customer"
            }
            text = messages[conditions]
            
        else:
            status = False
            text = "Invalid rental license"
            self.generateRequestFile()

        return status, text
