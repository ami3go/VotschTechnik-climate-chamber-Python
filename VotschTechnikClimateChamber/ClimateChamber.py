import socket
import math
from .transport import connect_socket, exchange_frame
from threading import RLock
from colorama import Fore, Back, Style
import time
import datetime

# The manuals with the documentation are really hard (or impossible) to
# find using Google. My code is based in Izaak's code [1]. He sent me 
# via email some manuals, in particular the one in reference [2] which 
# seems to have the most up to date information on the programming 
# interface. I found the document from reference [3] which has some 
# partial information, not as complete as [2] but better than nothing.
#
# The communication protocol of this climate chamber is among the worse 
# protocols I have worked with.
#
# [1] https://github.com/IzaakWN/ClimateChamberMonitor/blob/858ca67f8fbf2f89cf5b2d85955ca76395e694f4/chamber_commands.py
# [2] Operation manual, Communication protocol S!MPAC® simserv, file named "SIMPAC_SimServ_en_2019.05_64636625_new.pdf". I could not find this document on Internet.
# [3] Untitled document, http://lampx.tugraz.at/~hadley/semi/ch9/instruments/VT4002/Simpati_Simserv_Manual_(en).pdf

##
## Support functions
##

def range_check(val, min, max, val_name):
    if val > max:
        print(f"Wrong {val_name}: {val}. Max value should be < {max}")
        val = max
    if val < min:
        print(f"Wrong {val_name}: {val}. Should be >= {min}")
        val = min
    return val


def check_tolerance(value, target, tolerance=0.1):
    return target - tolerance <= value <= target + tolerance


def get_time():
    t = datetime.datetime.now()
    return f"{t.hour}:{t.minute}:{t.second}"




def _generate_list_of_all_possible_commands(dictionary):
	"""This function is for internal usage only. The argument <dictionary>
	is supposed to be <COMMANDS_DICT>."""
	if not isinstance(dictionary, dict): 
		return ['DELETE_ME_LALALALALALA'] 
	else: 
		return_list = [] 
		for key in dictionary.keys(): 
			sub_keys = _generate_list_of_all_possible_commands(dictionary[key]) 
			for sub_key in sub_keys: 
				return_list.append(f'{key} {sub_key}') 
		return sorted([s.replace(' DELETE_ME_LALALALALALA','') for s in return_list])
COMMANDS_DICT = {
	# This dictionary was created by Izaak, see reference [1]. I just adapted it a little bit to be more human readable, and fixed typos in command numbers.
	# See [2] section 5 for reference on these commands.
	# Those marked with ✅ I have checked in reference [2].
	'GET': {
		'CHAMBER': {
			'INFO': 99997, # ✅
			'STATUS': 10012, # ✅
		},
		'CONTROL_VARIABLE': {
			'NUMBER_OF': 11018, # ✅
			'NAME': 11026, # ✅
			'UNIT': 11023, # ✅
			'SET_POINT': 11002, # ✅
			'ACTUAL_VALUE': 11004, # ✅
			'INPUT_LIMIT_MIN': 11007, # ✅
			'INPUT_LIMIT_MAX': 11009, # ✅
			'WARNING_LIMIT_MIN': 11016, # ✅
			'WARNING_LIMIT_MAX': 11017, # ✅
			'ALARM_LIMIT_MIN': 11014, # ✅
			'ALARM_LIMIT_MAX': 11015, # ✅
		},
		'CONTROL_VALUE': {
			# ~ 'NUMBER_OF': 13007, This is bad documented in [2], it says "GET NUMBER OF SET VALUES" and description "Number of control values".
			'NAME': 13011, # ✅
			'UNIT': 13010, # ✅
			'SET_POINT': 13005, # ✅
			'INPUT_LIMIT_MIN': 13002, # ✅
			'INPUT_LIMIT_MAX': 13004, # ✅
		},
		'MEASURED_VALUE': {
			'NUMBER_OF': 12012, # ✅
			'NAME': 12019, # ✅
			'UNIT': 12016, # ✅
			'ACTUAL_VALUE': 12002, # ✅
			'WARNING_LIMIT_MIN': 12010, # ✅
			'WARNING_LIMIT_MAX': 12011, # ✅
			'ALARM_LIMIT_MIN': 12008, # ✅
			'ALARM_LIMIT_MAX': 12009, # ✅
		},
		'DIGITAL_IN': {
			'NUMBER_OF': 15004, # ✅
			'NAME': 15005, # ✅
			'VALUE': 15002, # ✅
		},
		'DIGITAL_OUT': {
			'NUMBER_OF': 14007, # ✅
			'NAME': 14010, # ✅
			'VALUE': 14003, # ✅
		},
		'MESSAGE': {
			'NUMBER_OF': 17002, # ✅
			'TEXT': 17007, # ✅
			'TYPE': 17005, # ✅
			'CATEGORY': 17111, # ✅
			'STATUS': 17009, # ✅
		},
		'ERROR': {
			# ~ 'PLC_LIST': 17012, Command 17012 is "RESET ALL ERRORS"
			# ~ 'ID_LIST': 17012, Command 17012 is "RESET ALL ERRORS"
		},
		'GRADIENT_UP': { 
			'VALUE': 11066, # ✅
		},
		'GRADIENT_DOWN': { 
			'VALUE': 11070, # ✅
		},
		'PROGRAM':{ # In reference [2] this is called PRG.
			'NUMBER': 19204, # ✅
			'NAME': 19031, # ✅
			'TOTAL_LOOPS': 19004, # ✅
			'COMPLETED_LOOPS': 19006, # ✅
			'START_DATETIME': 19208, # ✅
			'LEAD_TIME': 19010, # ✅
			'ACTIVE_TIME': 19021, # ✅
			'STATUS': 19210, # ✅
		},
	},
	'SET': {
		'CONTROL_VARIABLE': { 
			'SET_POINT': 11001, # ✅
		},
		'CONTROL_VALUE': { 
			'SET_POINT': 13006, # ✅
		},
		'DIGITAL_OUT': { 
			'VALUE': 14001, # ✅
		},
		'GRADIENT_UP': {
			'VALUE': 11068, # ✅
		},
		'GRADIENT_DOWN': { 
			'VALUE': 11072, # ✅
		},
		'PROGRAM':{
			'CONTROL': 19209, # ✅
			'TOTAL_LOOPS': 19003, # ✅
			'START_DATE': 19207, # ✅
		},
	},
	'START': {
		'MANUAL_MODE': 14001, # ✅
		'PROGRAM': 19014, # ✅
	},
	'STOP': {
		'PROGRAM': 19015, # ✅
	},
	'RESET': {
		'ERRORS': 17012, # ✅
	},
}
COMMANDS_LIST = _generate_list_of_all_possible_commands(COMMANDS_DICT)

# Protocol-level sanity bound for numbered digital outputs. The authoritative
# installed-output count is read from the device via
# `ClimateChamber.number_of_digital_outputs`; do not infer it from this value.
DIGITAL_OUTPUT_MAX = 64

# Gradient ranges accepted by this driver. Values follow the S!MPAC simserv
# manual (reference [2]) and remain subject to site/HIL verification.
GRADIENT_UP_LIMITS_C_PER_MIN = (0.01, 5.0)
GRADIENT_DOWN_LIMITS_C_PER_MIN = (0.01, 3.5)


class DigitalOutputError(ValueError):
	"""Invalid numbered digital output request or malformed capability reply."""


class DigitalOutputReadbackError(RuntimeError):
	"""The chamber did not report a boolean digital output state."""


def _validate_output_number(number):
	if type(number) is not int or not 1 <= number <= DIGITAL_OUTPUT_MAX:
		raise DigitalOutputError(
			f'<number> must be an int in 1..{DIGITAL_OUTPUT_MAX}, received {number!r}.')
	return number


def _validate_type(var, var_name, typ):
	if not isinstance(var, typ):
		raise TypeError(f'<{var_name}> must be of type {typ}, received object of type {type(var)}.')

def _validate_float(var, var_name):
	"""Return a finite float; numeric strings remain supported."""
	if isinstance(var, bool) or not isinstance(var, (int, float, str)):
		raise TypeError(f"<{var_name}> must be a finite number or numeric string.")
	try:
		value = float(var)
	except (ValueError, TypeError, OverflowError) as exc:
		raise ValueError(f"<{var_name}> is not a valid number.") from exc
	if not math.isfinite(value):
		raise ValueError(f"<{var_name}> must be finite.")
	return value

def create_command_string(command_number: str, *arguments):
	"""Given the command number and a list of arguments, creates the 
	string that has to be sent to the chamber. Note that this creates an 
	encoded string, i.e. a byte-string.
	
	- command_number: string, the number of the command as a five digit
	string, e.g. '11001'.
	- arguments: Arguments for the command. These arguments will be 
	converted into a string so if they need some formatting, you better
	give me strings already formatted."""
	# See page 5 of reference [2] or page 3 of [3].
	_validate_type(command_number, 'command_number', str)
	try:
		int(command_number)
	except:
		raise ValueError(f'<command_number> must be a string with an integer number, received {command_number} which I dont know how to convert into an integer number.')
	if len(command_number) != 5:
		raise ValueError(f'<command_number> musut be a string containing a 5 digits integer number, received {command_number}.')
	chamber_index = '1' # According to [2], "the chamber index is irrelevant and can always have the value 1"...
	if len(arguments) > 4:
		raise ValueError(f'The maximum number of arguments is 4, but received {len(arguments)}.')
	command_string = ''.encode('ascii')
	separator_character = b'\xb6' # ASCII code 182, according to [2] page 5.
	for element in [command_number, str(chamber_index)] + [str(arg) for arg in arguments]:
		if any(marker in element for marker in ('\r', '\n', '\xb6')):
			raise ValueError("Command argument contains a protocol delimiter.")
		command_string += element.encode('ascii') + separator_character
	command_string = command_string[:-1] + '\r'.encode('ascii')
	return command_string

def translate_command_name_to_command_number(command_name: str):
	"""Given a command name	returns the corresponding command number as 
	a string. Example:
	print(repr(translate_command_name_to_command_number('GET CONTROL_VARIABLE WARNING_LIMIT_MAX')))
	'11017'"""
	_validate_type(command_name, 'command_name', str)
	command_name = command_name.upper() # This makes this function case insensitive, more human.
	def recursive_search(commands_dict, command_name):
		current_command = command_name.split(' ')[0]
		if current_command not in commands_dict:
			return None
		else:
			if isinstance(commands_dict[current_command], dict):
				return recursive_search(commands_dict[current_command], ' '.join(command_name.split(' ')[1:]))
			else:
				return commands_dict[current_command]
	command_number = recursive_search(COMMANDS_DICT, command_name)
	if command_number is None:
		raise ValueError(f'Invalid command "{command_name}". This is a list of all possible command names: {COMMANDS_LIST}.')
	return str(command_number)

class StopNotVerified(RuntimeError):
	"""No positive evidence that a STOP attempt stopped the chamber."""


class ClimateChamber:
	def __init__(self, ip: str, temperature_min: float, temperature_max: float, timeout=1, temp_round = 2, port=2049):
		"""Creates an object of class ClimateChamber and starts the network connection to use it.
		- ip: string, IP address of the climate chamber to control.
		- temperature_min: float, minimum value of temperature to use. This is required for safety reasons to avoid accidentaly setting a temperature outside of this limit. This protection is implemented in this class, it does not touches anything into the climate chamber. If you use the methods provided by this class to control the temperature, everything should be fine. You can also set limits manually in the chamber itself using the control pannel.
		- temperature_max: float, maximum value of temperature to use. See `temperature_min` description."""
		self._temperature_min = _validate_float(temperature_min, 'temperature_min')
		self._temperature_max = _validate_float(temperature_max, 'temperature_max')
		if self._temperature_min >= self._temperature_max:
			raise ValueError("temperature_min must be lower than temperature_max")
		self._temp_round = int(temp_round)
		_validate_type(ip, 'ip', str)
		self._timeout = _validate_float(timeout, 'timeout')
		if self._timeout <= 0:
			raise ValueError("timeout must be positive")
		if type(port) is not int or not 1 <= port <= 65535:
			raise ValueError("port must be an integer in 1..65535")
		self._port = port
		self._communication_lock = RLock()
		self.socket = connect_socket(ip, self._port, self._timeout)


	def disconnect(self):
		with self._communication_lock:
			self.socket.close()


	def query_command_low_level(self, command_number, *arguments):
		"""Given the command number and the arguments, the command string is created and sent to the climate chamber. The response from the chamber to that command is returned without any processing."""
		string_to_send = create_command_string(str(command_number), *arguments)
		with self._communication_lock:
			return exchange_frame(self.socket, string_to_send, self._timeout)
	
	def query(self, command_name: str, *arguments):
		"""Given a command name (e.g. 'SET CONTROL_VALUE SET_POINT', for all available command names see `VotschTechnikClimateChamber.ClimateChamber.COMMANDS_LIST`) and the arguments, the command is sent to the chamber. Returns a list with the data from the response from the climate chamber. This function checks if the command was successfully accepted and executed by the climate chamber, or if there was any kind of error reported by the chamber; in such a case a RuntimeError is raised."""
		command_number = translate_command_name_to_command_number(command_name)
		raw_response = self.query_command_low_level(command_number, *arguments)
		# The protocol separates fields with 0xB6 and terminates with CR.
		fields = raw_response.rstrip(b'\r\n').split(b'\xb6')
		if not fields or fields[0] != b'1':
			raise RuntimeError(
			f'Chamber rejected or malformed command {command_name!r}: {raw_response!r}'
		)
		return [field.decode('utf-8', errors='replace') for field in fields[1:]]
	
	@property
	def serial_number(self):
		"""Returns the serial number as a string."""
		return self.query('get chamber info', 3)[0]
	
	@property
	def test_system_type(self):
		"""Returns the "test system type" (model?)."""
		return self.query('get chamber info', 1)[0]
	

	@property
	def year_manufactured(self):
		"""Returns the year manufactured as a string."""
		return f"{self.query('get chamber info', 2)[0]}"
	
	@property
	def idn(self):
		"""Returns a string with information to identify the climate chamber."""
		return f'Climate chamber vötschtechnik, {self.test_system_type}, serial N° {self.serial_number}, manufactured in {self.year_manufactured}'

	@property
	def id(self):
		"""Returns a string with information to identify the climate chamber."""
		return f'{self.test_system_type} SN:{self.serial_number}-{self.year_manufactured}'

	@property
	def temperature_measured(self):
		"""Returns the measured temperature as a float number in Celsius."""
		return round(float(self.query('GET CONTROL_VARIABLE ACTUAL_VALUE', 1)[0]),self._temp_round)
	

	@property
	def temperature_set_point(self):
		"""Returns the set temperature as a float number in Celsius."""
		return float(self.query('GET CONTROL_VARIABLE SET_POINT', 1)[0])


	@temperature_set_point.setter
	def temperature_set_point(self, celsius: float):
		"""Set the temperature in Celsius."""
		celsius = _validate_float(celsius, 'celsius')
		if not self._temperature_min <= celsius <= self._temperature_max:
			raise ValueError(f'Trying to set temperature to {celsius} °C which is outside the temperature limits configured for this instance. These limits allow to set the temperature between {self._temperature_min} and {self._temperature_max} °C.')
		else:
			self.query('SET CONTROL_VARIABLE SET_POINT', 1, str(celsius)) # This is based in an example for setting the temperature from [2] § 3.2.


	@property
	def temperature_min(self):
		"""Returns the minimum temperature limit in Celsius as a float number."""
		return self._temperature_min


	@temperature_min.setter
	def temperature_min(self, celsius: float):
		"""Set the minimum temperature limit in Celsius."""
		celsius = _validate_float(celsius, 'celsius')
		if celsius >= self._temperature_max:
			raise ValueError("temperature_min must be lower than temperature_max")
		self._temperature_min = celsius
	
	@property
	def temperature_max(self):
		"""Returns the maximum temperature limit in Celsius as a float number."""
		return self._temperature_max


	@temperature_max.setter
	def temperature_max(self, celsius: float):
		"""Set the maximum temperature limit in Celsius."""
		celsius = _validate_float(celsius, 'celsius')
		if celsius <= self._temperature_min:
			raise ValueError("temperature_max must exceed temperature_min")
		self._temperature_max = celsius


	@property
	def dryer(self):
		"""Returns either `True` or `False` depending on whether the status of the dryer is on or off."""
		return self.read_digital_output(8)


	@dryer.setter
	def dryer(self, status: bool):
		"""Turns on or off the dryer if status is True or False respectively."""
		self.set_digital_output(8, status)
		time.sleep(1)
	


	@property
	def compressed_air(self):
		"""Returns either `True` or `False` depending on whether the status of the compressed air is on or off."""
		return self.read_digital_output(7)


	@compressed_air.setter
	def compressed_air(self, status: bool):
		"""Turns on or off the compressed air if status is True or False respectively."""
		self.set_digital_output(7, status)
		time.sleep(1)

	@property
	def number_of_digital_outputs(self):
		"""Number of digital outputs reported by the chamber (command 14007)."""
		fields = self.query('GET DIGITAL_OUT NUMBER_OF')
		value = fields[0] if fields else ''
		try:
			count = int(value)
		except (TypeError, ValueError):
			raise DigitalOutputError(
				f'Chamber reported an invalid digital output count: {value!r}.') from None
		if not 1 <= count <= DIGITAL_OUTPUT_MAX:
			raise DigitalOutputError(
				f'Chamber reported digital output count {count}, outside 1..{DIGITAL_OUTPUT_MAX}.')
		return count

	def digital_output_name(self, number: int) -> str:
		"""Return the device-reported name of one numbered digital output."""
		number = _validate_output_number(number)
		fields = self.query('GET DIGITAL_OUT NAME', number)
		name = fields[0].strip() if fields else ''
		if not name:
			raise DigitalOutputError(
				f'Chamber reported no name for digital output {number}.')
		return name

	def read_digital_output(self, number: int) -> bool:
		"""Return the verified boolean state of one numbered digital output."""
		number = _validate_output_number(number)
		fields = self.query('GET DIGITAL_OUT VALUE', number)
		value = fields[0] if fields else ''
		if value == '0':
			return False
		if value == '1':
			return True
		raise DigitalOutputReadbackError(
			f'Digital output {number} readback was not boolean: {value!r}.')

	def set_digital_output(self, number: int, state: bool) -> None:
		"""Write one numbered digital output; the caller must verify readback."""
		number = _validate_output_number(number)
		if type(state) is not bool:
			raise DigitalOutputError(
				f'<state> must be a bool, received {state!r}.')
		self.query('SET DIGITAL_OUT VALUE', number, 1 if state else 0)

	def start(self):
		"""Starts the climate chamber."""
		if self.is_running == False:
			self.query('START MANUAL_MODE', 1, 1)
			time.sleep(1)
		
	
	def stop(self, verify_timeout=3.0):
		"""Attempt STOP regardless of prior status; require stopped readback.

		A command/response failure is ambiguous: the chamber may still be
		running, so callers must treat errors as UNKNOWN and intervene locally.
		This method is NOT an emergency stop.
		"""
		verify_timeout = _validate_float(verify_timeout, 'verify_timeout')
		if verify_timeout <= 0:
			raise ValueError("verify_timeout must be positive")
		try:
			self.query('START MANUAL_MODE', 1, 0)
		except Exception as exc:
			raise StopNotVerified('STOP outcome unknown: command failed or reply lost') from exc
		deadline = time.monotonic() + verify_timeout
		while True:
			try:
				if self.is_running is False:
					return
			except Exception as exc:
				raise StopNotVerified('STOP attempted but status readback failed') from exc
			if time.monotonic() >= deadline:
				raise StopNotVerified('STOP attempted but chamber still reports running')
			time.sleep(min(0.1, max(0, deadline - time.monotonic())))

	@property
	def is_running(self):
		"""Returns True if the climate chamber is running and False otherwise."""
		return self.read_digital_output(1)

	@property
	def gradient_up(self):
		return float(self.query('GET GRADIENT_UP VALUE', 1)[0])

	@property
	def gradient_up_range(self):
		"""(min, max) accepted by `gradient_up`, treated as °C/min per the manual.

		The unit/range still requires site/HIL verification; this property is
		read-only metadata and never mutates the chamber."""
		return GRADIENT_UP_LIMITS_C_PER_MIN

	@gradient_up.setter
	def gradient_up(self, celsius: float):
		"""Set the upward setpoint gradient in °C/min (manual-derived limits)."""
		celsius = _validate_float(celsius, 'celsius')
		min_val, max_val = GRADIENT_UP_LIMITS_C_PER_MIN
		if not min_val <= celsius <= max_val:
			raise ValueError(
				f'Trying to set the upward gradient to {celsius} °C/min which is outside the supported range '
				f'{min_val}..{max_val} °C/min.')
		self.query('SET GRADIENT_UP VALUE', 1,
				   str(celsius))  # This is based in an example for setting the temperature from [2] § 3.2.

	@property
	def gradient_down(self):
		return float(self.query('GET GRADIENT_DOWN VALUE', 1)[0])

	@property
	def gradient_down_range(self):
		"""(min, max) accepted by `gradient_down`, treated as °C/min per the manual.

		The unit/range still requires site/HIL verification; this property is
		read-only metadata and never mutates the chamber."""
		return GRADIENT_DOWN_LIMITS_C_PER_MIN

	@gradient_down.setter
	def gradient_down(self, celsius: float):
		"""Set the downward setpoint gradient in °C/min (manual-derived limits)."""
		celsius = _validate_float(celsius, 'celsius')
		min_val, max_val = GRADIENT_DOWN_LIMITS_C_PER_MIN
		if not min_val <= celsius <= max_val:
			raise ValueError(
				f'Trying to set the downward gradient to {celsius} °C/min which is outside the supported range '
				f'{min_val}..{max_val} °C/min.')
		self.query('SET GRADIENT_DOWN VALUE', 1,
				   str(celsius))  # This is based in an example for setting the temperature from [2] § 3.2.

	def set_and_wait(self, tset=25, wait_after_min=0):
		# set chamber to target temperatures
		self.temperature_set_point = tset
		self.start()

		# wait while temperature inside get equal to target value
		wait_for_target_temp = True  # variable to store status whether we reach target temperature
		wait_period = 10  # seconds,  period of checking temperature and print message
		while wait_for_target_temp == True:
			temp_current = round(self.temperature_measured, 2)  # read current temperature
			if check_tolerance(temp_current, tset, 0.8):
				print(f"{Fore.BLUE}{get_time()} Current temperature is "
					  f"{temp_current} C, "
					  f"target: {tset} C{Style.RESET_ALL}")
				wait_for_target_temp = False
			else:
				print(f"{Fore.YELLOW}{get_time()} Current temperature is "
					  f"{temp_current} C, "
					  f"target: {tset} C{Style.RESET_ALL}")
				time.sleep(wait_period)

		# wait for thermal equilibrium
		wait_cycle = int(wait_after_min)
		if wait_after_min != 0:
			for i in range(wait_cycle):
				print(f"{Fore.GREEN}{get_time()} *** Dwell time: {wait_after_min - i} min, "
					  f"Current Temperature: {round(self.temperature_measured, 2)} C{Style.RESET_ALL}")
				time.sleep(60)
		time.sleep((wait_after_min - wait_cycle) * 60)

if __name__ == '__main__':
	
	climate_chamber = ClimateChamber(ip = 'localhost', temperature_min = -20, temperature_max = 20)
	print(climate_chamber.idn)
	climate_chamber.set_and_wait(20, 1)
	climate_chamber.stop()