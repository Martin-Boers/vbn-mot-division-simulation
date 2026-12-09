from itertools import count

import numpy as np
import simpy
import random
import math
import csv

#Set random seed to make runs deterministic
RANDOM_SEED = 181
random.seed(RANDOM_SEED)

#Set the time to run the simulation for half a year (26 weeks)
DURATION_IN_DAYS = 7 * 26

#Start with just two types of products
FRESH = "Fresh"
AMBIENT = "Ambient"
FROZEN = "Frozen"
FRUITANDVEG = "Fruit and Vegetables"

TYPES = {FRESH, AMBIENT, FROZEN, FRUITANDVEG}

#Keep track of the source of the products. Might be smart to keep local/regional/national donations separated as well.
DONATION = "Donation"
ESF = "ESF"
PURCHASED = "Purchased"
GFB = "GFB"

SOURCES = {DONATION, ESF, PURCHASED, GFB}

MOUTHS_TO_FEED_PER_HOUSEHOLD = 2.5 #Assuming 2.5 mouths per household on average. Used since this factor is used in the excels of the RDC's at the moment. Found in the interviews/observations.

#RDC factors of incoming donations
RDC_PURCHASED_PRODUCTS = 2
RDC_FRUITANDVEG_PRODUCTS = 2.4
RDC_REGIONAL_PRODUCTS = 3.4
RDC_NATIONAL_PRODUCTS = 8

RDC_TOTAL_EXPECTED = 15.8 # Expected items from the RDC

RDC_FRUITANDVEG_VARIANCE = 0.25 #Depends on amounts, not a lot of variance, but some.
RDC_REGIONAL_VARIANCE = 0.5 #A lot of variance for regional donations.
RDC_NATIONAL_VARIANCE = 0.1 #In general, since large amounts are divided nationally and some are already published before delivery, variance is low.

#Test data for the simulation
RDCS = [
    {"name": "RDC1"},
    {"name": "RDC2"}
    ]

#The real RDC's. Data used from the RDC factors with equal distribution
REALRDCS = [
    {"name": "Arnhem"},
    {"name": "Brabant Zeeland"},
    {"name": "Drenthe+"},
    {"name": "Friesland"},
    {"name": "Groningen"},
    {"name": "Haaglanden"},
    {"name": "Limburg"},
    {"name": "Noord Holland"},
    {"name": "Rotterdam"},
    {"name": "Salland Twente"}
    ]

#Test data for the food banks
FOODBANKS = [
    {"name": "Foodbank1_1", "rdc": "RDC1", "mouthsToFeed": 100, "daysTillNextGiveout": 3, "minCE": 5, "maxCE": 15, "avgCE": 10},
    {"name": "Foodbank1_2", "rdc": "RDC1", "mouthsToFeed": 200, "daysTillNextGiveout": 4, "minCE": 40, "maxCE": 50, "avgCE": 45},
    {"name": "Foodbank2_1", "rdc": "RDC2", "mouthsToFeed": 50, "daysTillNextGiveout": 3, "minCE": 20, "maxCE": 30, "avgCE": 25},
    {"name": "Foodbank2_2", "rdc": "RDC2", "mouthsToFeed": 250, "daysTillNextGiveout": 4, "minCE": 20, "maxCE": 30, "avgCE": 25},
]

#Some flags for testing prints
PRINT_DONATIONS = False
PRINT_NO_REGIONAL_DONATIONS = False
PRINT_RDC_DIVISION = False
PRINT_FOODBANK_GIVEOUTS = True
PRINT_FOODBANK_GIVEOUTS_DETAILED = False
PRINT_REMOVED_SPOILED_PRODUCTS = False
PRINT_DAY_WARNINGS = False

#Per scenario/evaluation flags and variables to change
EVALUATION_LESS_LOCAL_DONATIONS = False
EVALUATION_LESS_LOCAL_DONATIONS_MULT_FACTOR = 0.925 #Evaluation for 7.5%

EVALUATION_MORE_MOUTHS_TO_FEED = False
EVALUATION_MORE_MOUTHS_TO_FEED_MULT_FACTOR = 1.075 #Evaluation for 7.5%

EVALUATION_BUYING_MORE_PRODUCTS = False
EVALUATION_BUYING_MORE_PRODUCTS_AMOUNT = 1 #Evaluation for 1 and 2 extra products per household per week for the RDC's.

SCENARIO_DIVISION_ON_SHORTAGES = False
SCENARIO_DIVISION_ON_DEMAND = False
#Variables for the amount of demand a food bank wants from the RDC. Calculate a number at random each week between these values.
RANDOM_MINIMUM_DEMAND = 10
RANDOM_MAXIMUM_DEMAND = 25

EVALUATION_SENSITIVITY_ANALYSIS_HIGH = False
EVALUATION_SENSITIVITY_ANALYSIS_HIGH_MULT_FACTOR = 1.2 #Evaluation for +20%

EVALUATION_SENSITIVITY_ANALYSIS_LOW = False
EVALUATION_SENSITIVITY_ANALYSIS_LOW_MULT_FACTOR = 0.8 #Evaluation for -20%

#Days of the week for some logic
MON = "Monday"
TUE = "Tuesday"
WED = "Wednesday"
THU = "Thursday"
FRI = "Friday"
SAT = "Saturday"
SUN = "Sunday"

MON_NUM = 0
TUE_NUM = 1
WED_NUM = 2
THU_NUM = 3
FRI_NUM = 4
SAT_NUM = 5
SUN_NUM = 6

def getCurrentWeekday(env):
    dayNumber = env.now % 7
    match dayNumber:
        case 0:
            return MON
        case 1:
            return TUE
        case 2:
            return WED
        case 3:
            return THU
        case 4:
            return FRI
        case 5:
            return SAT
        case 6:
            return SUN

class Product:
    def __init__(self, type, quantity, expirationDays, source, name="Other"):
        self.type = type
        self.quantity = quantity
        self.expirationDays = expirationDays
        self.source = source
        self.name = name

#Regional distribution center
class RDC:
    def __init__(self, env, name, mouthsToFeed, expectedRegionalCE, expectedNationalCE, expectedFruitAndVegetables):
        self.env = env
        self.name = name
        self.mouthsToFeed = mouthsToFeed
        self.expectedRegionalCE = expectedRegionalCE
        self.expectedNationalCE = expectedNationalCE
        self.expectedFruitAndVegetables = expectedFruitAndVegetables
        self.inventory = {}
        self.measurementSpoiled = 0
        self.houseHolds = round(mouthsToFeed / MOUTHS_TO_FEED_PER_HOUSEHOLD)
        
        for productType in TYPES:
            self.inventory[productType] = []

        env.process(self.recieveESFProducts()) # Start the ESF receiving process
        env.process(self.recieveFruitAndVegetables())  # Start the fruit and vegetables receiving process
        env.process(self.recieveNationalDonations())  # Start the national donations receiving process

    def receiveDonation(self, product):
        self.inventory[product.type].append(product)
        if PRINT_DONATIONS:
            print(f"[Day {self.env.now}] RDC {self.name} received {product.quantity} of {product.type} (Expires in {product.expirationDays})")

    def addDayAndCheckSpoiledProducts(self):
        # Check for spoiled products and remove them from inventory
        for productType in TYPES:
            for product in self.inventory[productType][:]:  # Iterate over all product types and their products
                product.expirationDays -= 1
                if product.expirationDays <= 0:
                    self.inventory[productType].remove(product)
                    self.measurementSpoiled += product.quantity

                if PRINT_REMOVED_SPOILED_PRODUCTS:
                    print(f"[Day {self.env.now}] RDC {self.name} removed {product.quantity} of {product.type} due to spoilage")

    def recieveRegionalDonations(self):
        # Simulate receiving regional donations
        productType = random.choice(list({FRESH, AMBIENT, FRUITANDVEG}))  # Randomly choose a product type for the donation

        # Calculate the average amount of regional donations
        regionalQuantityAverage = self.expectedRegionalCE / 5
        lowLimit = regionalQuantityAverage * (1 - RDC_REGIONAL_VARIANCE)
        highLimit = regionalQuantityAverage * (1 + RDC_REGIONAL_VARIANCE)
        quantity = round(random.triangular(lowLimit, regionalQuantityAverage, highLimit)) #Randomize the amount of products recieved based on the average per day and variance.

        if (quantity <= 0):
            if PRINT_NO_REGIONAL_DONATIONS:
                print(f"[Day {self.env.now}] RDC {self.name} received no regional donations today.")
                return

        expirationDays = random.randint(3, 7) #Determine a random expiration for regional donations
        product = Product(productType, quantity, expirationDays, DONATION, productType)
        self.receiveDonation(product)

    #Process to recieve ESF products, is simple, get 2 products per household.
    def recieveESFProducts(self):
        while True:

            quantity = RDC_PURCHASED_PRODUCTS * self.houseHolds  # Calculate the quantity based on the number of households

            if EVALUATION_BUYING_MORE_PRODUCTS:
                quantity += EVALUATION_BUYING_MORE_PRODUCTS_AMOUNT * self.houseHolds  # Increase quantity based on evaluation setting

            self.receiveDonation(Product(AMBIENT, quantity, 365, ESF, AMBIENT))
            yield self.env.timeout(7)  # Wait for a week before receiving the next ESF products


    def recieveFruitAndVegetables(self):
        yield self.env.timeout(TUE_NUM)  # Wait untill Tuesday to receive fruit and vegetables.
        while True:
            #Determine the amount of products coming in:
            lowLimit = self.expectedFruitAndVegetables * (1 - RDC_FRUITANDVEG_VARIANCE)
            highLimit = self.expectedFruitAndVegetables * (1 + RDC_FRUITANDVEG_VARIANCE)
            quantity = round(random.triangular(lowLimit, self.expectedFruitAndVegetables, highLimit))

            #Fruit and vegetables based on the amount collected by the GFB and similar
            self.receiveDonation(Product(FRUITANDVEG, quantity, 7, GFB, FRUITANDVEG))
            yield self.env.timeout(7)  # Wait for a week before receiving the next fruit and vegetables

    # Simulate receiving national donations
    def recieveNationalDonations(self):
        while True:

            productType = random.choice(list({FRESH, AMBIENT, FROZEN}))  # Randomly choose a product type for the donation

            lowLimit = self.expectedNationalCE * (1 - RDC_NATIONAL_VARIANCE)
            highLimit = self.expectedNationalCE * (1 + RDC_NATIONAL_VARIANCE)
            quantity = round(random.triangular(lowLimit, self.expectedNationalCE, highLimit)) #Randomize the amount of products recieved based on the average per day and variance.

            expirationDays = 3 * 7
            if (productType == FROZEN):
                expirationDays = 2 * 30
            if (productType == AMBIENT):
                expirationDays = 6 * 30

            product = Product(productType, quantity, expirationDays, DONATION, productType)
            self.receiveDonation(product)

            yield self.env.timeout(7)  # Wait for a week before receiving the next national donations



    def divideFoodToFoodbanks(self, foodbanks):
        # Divide the inventory among the food banks in the region
        totalMouthsToFeed = sum(fb.mouthsToFeed for fb in foodbanks)
        
        #The division is as follows: First anything that expires should be sent out.
        #Then anything that is left and has enough in stock for the food banks should be divided.
        for productType in TYPES:
            for product in self.inventory[productType][:]:

                sentQuantity = 0

                for foodbank in foodbanks:
                    if foodbank.rdc != self:
                        continue  # Skip food banks that are not in this RDC's region
        
                    percentage = foodbank.mouthsToFeed / totalMouthsToFeed
                    quantityToSend = round(max(1, product.quantity * percentage)) #Small risk to sent out more than available due to rounding, but should be fine for this simulation. #Send at least one to prevent infinite loops

                    if quantityToSend <= 0:
                        continue  # Skip if there's nothing to send                   

                    productToSend = Product(product.type, quantityToSend, product.expirationDays, product.source, product.name)
                    sentQuantity += quantityToSend
                    foodbank.receiveRdcShipment(productToSend)
                    if PRINT_RDC_DIVISION:
                        print(f"[Day {self.env.now}] RDC {self.name} sent {quantityToSend} of {productType} to {foodbank.name}")

                # Remove the sent quantity from the RDC's inventory
                product.quantity -= sentQuantity
                if (product.quantity <= 0):
                    self.inventory[productType].remove(product)

    def divideFoodProcessOnShortages(self, foodbanks):
        # First scenario: Fill the local food bank with enough to meet demand first, then continue with division.

        while any(fb.requiredForWeekGoal > 0 for fb in foodbanks):  # Continue until all food banks have met their shortage

            #Check if stock is empty, if so, break the loop.
            if all(len(self.inventory[productType]) == 0 for productType in TYPES):
                break

            #Calculate the total mouths to feed for food banks that have a shortage.
            foodbanksWithShortage = [fb for fb in foodbanks if fb.requiredForWeekGoal > 0]
            totalMouthsForShortage = sum(fb.mouthsToFeed for fb in foodbanksWithShortage)

            for productType in TYPES:
                for product in self.inventory[productType][:]:

                    sentQuantity = 0

                    for foodbank in foodbanks:
                        if foodbank.requiredForWeekGoal <= 0:
                            continue  # Skip food banks that no longer have a shortage

                        if foodbank.rdc != self:
                            continue  # Skip food banks that are not in this RDC's region
            
                        percentage = foodbank.mouthsToFeed / totalMouthsForShortage
                        quantityToSend = round(max(1, product.quantity * percentage)) #Small risk to sent out more than available due to rounding, but should be fine for this simulation. #Send at least one to prevent infinite loops

                        if quantityToSend <= 0:
                            continue  # Skip if there's nothing to send

                        # Limit to the required amount for the food bank
                        if quantityToSend > foodbank.requiredForWeekGoal:
                            quantityToSend = foodbank.requiredForWeekGoal            

                        productToSend = Product(product.type, quantityToSend, product.expirationDays, product.source, product.name)
                        sentQuantity += quantityToSend
                        foodbank.receiveRdcShipment(productToSend)
                        foodbank.requiredForWeekGoal -= quantityToSend
                        if PRINT_RDC_DIVISION:
                            print(f"[Day {self.env.now}] RDC {self.name} sent {quantityToSend} of {productType} to {foodbank.name}")

                    # Remove the sent quantity from the RDC's inventory
                    product.quantity -= sentQuantity
                    if (product.quantity <= 0):
                        self.inventory[productType].remove(product)

        #Once the shortages have been resolved, continue with the normal division of food to food banks.
        self.divideFoodToFoodbanks(foodbanks)
            
    
    def divideFoodProcessOnDemand(self, foodbanks):
        while any(fb.requiredForWeekGoal > 0 for fb in foodbanks):  # Continue until all food banks have met their demand

            if all(len(self.inventory[productType]) == 0 for productType in TYPES):
                break  # Break if stock is empty

            totalMouthsWithDemand = sum(fb.mouthsToFeed for fb in foodbanks if fb.requiredForWeekGoal > 0)

            #Combine inventory in one list:
            totalInventory = []

            for productType in TYPES:
                for product in self.inventory[productType]:
                    totalInventory.append(product)

            #Sort inventory first on expiration data, so the oldest products are given out first.
            totalInventory.sort(key=lambda x: x.expirationDays)

            for product in totalInventory:
                sentQuantity = 0

                for foodbank in foodbanks:
                    if foodbank.requiredForWeekGoal <= 0:
                        continue  # Skip food banks that no longer have a demand

                    if foodbank.rdc != self:
                        continue  # Skip food banks that are not in this RDC's region
            
                    percentage = foodbank.mouthsToFeed / totalMouthsWithDemand
                    quantityToSend = round(max(1, product.quantity * percentage)) #Small risk to sent out more than available due to rounding, but should be fine for this simulation. #Send at least one to prevent infinite loops

                    if quantityToSend <= 0:
                        continue  # Skip if there's nothing to send

                    # Limit to the demanded amount for the food bank
                    if quantityToSend > foodbank.requiredForWeekGoal:
                        quantityToSend = foodbank.requiredForWeekGoal            

                    productToSend = Product(product.type, quantityToSend, product.expirationDays, product.source, product.name)
                    sentQuantity += quantityToSend
                    foodbank.receiveRdcShipment(productToSend)
                    foodbank.requiredForWeekGoal -= quantityToSend
                    if PRINT_RDC_DIVISION:
                        print(f"[Day {self.env.now}] RDC {self.name} sent {quantityToSend} of {product.type} to {foodbank.name}")

                # Remove the sent quantity from the RDC's inventory
                product.quantity -= sentQuantity
                if (product.quantity <= 0):
                    self.inventory[product.type].remove(product) #Remove from inventory
                else:
                    #If there is still stock left of the product, break the loop to recalculate the total mouths with demand and continue with the same product, due to expiration!
                    break

#Local food banks
class Foodbank:
    def __init__(self, env, name, rdc, mouthsToFeed, daysTillNextGiveout, minCE, maxCE, avgCE):
        self.env = env
        self.name = name
        self.mouthsToFeed = mouthsToFeed
        self.houseHolds = round(mouthsToFeed / MOUTHS_TO_FEED_PER_HOUSEHOLD)
        self.daysTillNextGiveout = daysTillNextGiveout #Used to start on a certain day of the week, then every 7 days.
        self.minCE = minCE
        self.maxCE = maxCE
        self.avgCE = avgCE
        self.originalHouseholds = self.houseHolds
        self.inventory = []
        self.rdc = rdc #Represents the RDC from the region this food bank is in
        self.measurementSpoiled = 0
        self.measureProductsPerHouseholdPerWeek = []
        self.wantedDemandPerWeek = 0
        self.requiredForWeekGoal = 0
        self.hadShortageThisWeek = False

        if EVALUATION_LESS_LOCAL_DONATIONS:
            #When the local donations are less, the amount loaded for the CE should be lowered.
            self.minCE = round(self.minCE * EVALUATION_LESS_LOCAL_DONATIONS_MULT_FACTOR)
            self.maxCE = round(self.maxCE * EVALUATION_LESS_LOCAL_DONATIONS_MULT_FACTOR)
            self.avgCE = round(self.avgCE * EVALUATION_LESS_LOCAL_DONATIONS_MULT_FACTOR)

        if EVALUATION_MORE_MOUTHS_TO_FEED:
            self.mouthsToFeed = round(self.mouthsToFeed * EVALUATION_MORE_MOUTHS_TO_FEED_MULT_FACTOR)
            self.houseHolds = round(self.houseHolds * EVALUATION_MORE_MOUTHS_TO_FEED_MULT_FACTOR)

    #Local donations are set within a range every week, calculate the amount of products recieved based on the input.
    def receiveLocalDonations(self):
        randomWeekCE = round(random.triangular(self.minCE, self.maxCE, self.avgCE))
        product = Product(AMBIENT, randomWeekCE, 100, DONATION, AMBIENT)
        self.inventory.append(product)

        #Calculate the needed amount for reaching the goal of 25 products per household per week
        if SCENARIO_DIVISION_ON_SHORTAGES:
            #Determine the amount of products the foodbank still needs to reach the goal, based on inventory and local donations.
            neededCE = (self.houseHolds * 25) - randomWeekCE - sum(product.quantity for product in self.inventory)
            self.requiredForWeekGoal = max(neededCE, 0)

            # Mark the food bank as having a shortage if the needed amount exceeds the expected amount from the RDC.
            if neededCE > 0:
                self.hadShortageThisWeek = True

        if SCENARIO_DIVISION_ON_DEMAND:
            #Set a random wanted demand, between two values for this week. The demand will always at least be to reach the goal.
            expectedMinLocalCE = round(self.minCE / self.houseHolds)
            requiredCE = max(25 - expectedMinLocalCE, 0)

            # If the food bank is still in need of items, assume demand to be between the required items and the maximum of 25 to reach the goal.
            randomDemand = random.randint(requiredCE, RANDOM_MAXIMUM_DEMAND)

            #If the food bank already has enough, assume the demand is low and mainly for variety. So determine between 0 and the minimum.
            if requiredCE == 0:
                randomDemand = random.randint(0, RANDOM_MINIMUM_DEMAND)

            self.wantedDemandPerWeek = max(randomDemand, requiredCE)
            self.requiredForWeekGoal = self.wantedDemandPerWeek * self.houseHolds

    def receiveRdcShipment(self, product):
        self.inventory.append(product)

    #Should be it's own process, for now to determine order of events, called from another process.
    def giveOutFoodProcess(self):
        #Determine the week
        weekNumber = math.floor(self.env.now / 7) + 1

        #Hand out all products in inventory. No stock is kept at the local food bank for this simulation
        productPerHousehold = 0
        for product in self.inventory[:]:
            #Determine quantities per household and remove from inventory.
            productPerHousehold += product.quantity / self.houseHolds
            self.inventory.remove(product)
            if PRINT_FOODBANK_GIVEOUTS_DETAILED:
                print(f"[Day {self.env.now}] Foodbank {self.name} gave out {product.quantity} of {product.type} {product.name} from {product.source} to customers")

            #If this food bank had a shortage this week, do not hand out more then 25 and keep some in inventory for next week
            if SCENARIO_DIVISION_ON_SHORTAGES and self.hadShortageThisWeek:
                if productPerHousehold >= 25:
                    if PRINT_FOODBANK_GIVEOUTS:
                        print(f"[Day {self.env.now}] Foodbank {self.name} stopped giving out food due to shortage.")
                    break

        #Round the amount of products given out. A package overall always has an even amount of products.
        productPerHousehold = round(productPerHousehold)
        self.hadShortageThisWeek = False #Reset

        #Report the statistics for this week.
        self.measureProductsPerHouseholdPerWeek.append(productPerHousehold)
        if PRINT_FOODBANK_GIVEOUTS:
            print(f"[Day {self.env.now}] Foodbank {self.name} gave out {productPerHousehold} per 2-person household in week {weekNumber}")


# Processes to run in the simulation:
def mainDailyRun(env, rdcs, foodbanks):
    while True:
        currentDay = env.now
        dayOfWeek = currentDay % 7

        if (dayOfWeek == SAT_NUM or dayOfWeek == SUN_NUM): #Saturday or Sunday
            #No shipments on weekends, just wait for the next day
            if PRINT_DAY_WARNINGS:
                print(f"[Day {currentDay}] Today is {getCurrentWeekday(env)}, no shipments.")
            yield env.timeout(1)
            continue

        #First check for spoiled products in the RDC. Always do this at the beginning of the day.
        for rdc in rdcs:
            rdc.addDayAndCheckSpoiledProducts()

        #Daily recieving of regional donations:
        for rdc in rdcs:
            rdc.recieveRegionalDonations()
        
        yield env.timeout(1)

def divideFoodAndGiveOutFood(env, rdcs, foodbanks):
    yield env.timeout(THU_NUM)  # Wait till thursday before giving out food.
    while True:

        # First determine how much local donations each local food bank recieved.
        for foodbank in foodbanks:
            foodbank.receiveLocalDonations()

        if PRINT_DAY_WARNINGS:
            print(f"[Day {env.now}] Starting weekly food division on {getCurrentWeekday(env)}.")

        #Divide food to foodbanks and give out food to customers
        for rdc in rdcs:
            rdcFoodbanks = [fb for fb in foodbanks if fb.rdc == rdc]

            # Type of division depends on the scenario 
            if SCENARIO_DIVISION_ON_SHORTAGES:
                rdc.divideFoodProcessOnShortages(rdcFoodbanks)
            elif SCENARIO_DIVISION_ON_DEMAND:
                rdc.divideFoodProcessOnDemand(rdcFoodbanks)
            else:
                rdc.divideFoodToFoodbanks(rdcFoodbanks)

        if PRINT_DAY_WARNINGS:
            print(f"[Day {env.now}] Food devided. Giving out food on {getCurrentWeekday(env)}.")

        #Give out food to customers
        for foodbank in foodbanks:
            foodbank.giveOutFoodProcess()

        yield env.timeout(7) #Wait for next week.

def calc_foodbank_ce(value, households):
    return max((value - RDC_TOTAL_EXPECTED), 0) * households

#Main simulation run and settings (load all information)
def run_simulation():
    #Create the simulation environment
    env = simpy.Environment()

    with open("simulation-input-data.csv") as fp:
        reader = csv.reader(fp, delimiter=";", quotechar='"')
        next(reader, None)  # skip the headers
        data_read = [row for row in reader]

    print(data_read)

    foodbanksFromCSV = []

    for row in data_read:
        foodbank = {
            "name": row[0],
            "rdc": row[1],
            "mouthsToFeed": int(row[2]),
            "daysTillNextGiveout": THU_NUM,
            "minCE": int(row[3]),
            "maxCE": int(row[4]),
            "avgCE": int(row[5])
        }
        foodbanksFromCSV.append(foodbank)

    loadedRDCdata = REALRDCS
    loadedFoodbankData = foodbanksFromCSV

    if EVALUATION_SENSITIVITY_ANALYSIS_HIGH:
        for fb in loadedFoodbankData:
            fb["minCE"] = round(fb["minCE"] * EVALUATION_SENSITIVITY_ANALYSIS_HIGH_MULT_FACTOR)
            fb["maxCE"] = round(fb["maxCE"] * EVALUATION_SENSITIVITY_ANALYSIS_HIGH_MULT_FACTOR)
            fb["avgCE"] = round(fb["avgCE"] * EVALUATION_SENSITIVITY_ANALYSIS_HIGH_MULT_FACTOR)

    if EVALUATION_SENSITIVITY_ANALYSIS_LOW:
        for fb in loadedFoodbankData:
            fb["minCE"] = round(fb["minCE"] * EVALUATION_SENSITIVITY_ANALYSIS_LOW_MULT_FACTOR)
            fb["maxCE"] = round(fb["maxCE"] * EVALUATION_SENSITIVITY_ANALYSIS_LOW_MULT_FACTOR)
            fb["avgCE"] = round(fb["avgCE"] * EVALUATION_SENSITIVITY_ANALYSIS_LOW_MULT_FACTOR)

    #Calculate mouths to feed for each RDC based on the food banks in their region
    for rdc in loadedRDCdata:
        mouthsToFeed = sum(fb["mouthsToFeed"] for fb in loadedFoodbankData if fb["rdc"] == rdc["name"])
        rdc["mouthsToFeed"] = mouthsToFeed
        rdc["households"] = round(mouthsToFeed / MOUTHS_TO_FEED_PER_HOUSEHOLD)

    for fb in loadedFoodbankData:
        mouthsToFeed = fb["mouthsToFeed"]
        fb["households"] = round(mouthsToFeed / MOUTHS_TO_FEED_PER_HOUSEHOLD)
        fb["minCE"] = calc_foodbank_ce(fb["minCE"], fb["households"])
        fb["maxCE"] = calc_foodbank_ce(fb["maxCE"], fb["households"])
        fb["avgCE"] = calc_foodbank_ce(fb["avgCE"], fb["households"])

    #Create RDC's and Foodbanks with correct variables for donations based on loaded data.
    rdcs = [RDC(env, rdc["name"], rdc["mouthsToFeed"], rdc["households"]* RDC_REGIONAL_PRODUCTS, rdc["households"]* RDC_NATIONAL_PRODUCTS, rdc["households"] * RDC_FRUITANDVEG_PRODUCTS) for rdc in loadedRDCdata]
    foodbanks = [Foodbank(env, fb["name"], next(rdc for rdc in rdcs if rdc.name == fb["rdc"]), fb["mouthsToFeed"], fb["daysTillNextGiveout"], fb["minCE"], fb["maxCE"], fb["avgCE"]) for fb in loadedFoodbankData]

    #Start the daily run process
    env.process(mainDailyRun(env, rdcs, foodbanks))

    #Start the weekly process to divide food and give out food
    env.process(divideFoodAndGiveOutFood(env, rdcs, foodbanks))

    #Run the simulation for the specified duration
    env.run(until=DURATION_IN_DAYS)

    rdcData = []

    #Print important information as outcome of the simulation:
    for rdc in rdcs:
        rdcData.append((rdc.name, rdc.measurementSpoiled))
        print(f"RDC {rdc.name} had {rdc.measurementSpoiled} spoiled products during the simulation.")

    foodbankData = []

    for foodbank in foodbanks:
        averageProductsGivenOut = np.average(foodbank.measureProductsPerHouseholdPerWeek)
        foodbankData.append((foodbank.name, foodbank.rdc.name, round(averageProductsGivenOut), foodbank.mouthsToFeed))
        print(f"Foodbank {foodbank.name} gave out an average of {averageProductsGivenOut:.1f} products per 2-person household per week during the simulation.")

    #Output the run data in csv format for further analysis in excel or other tools
    np.savetxt("simulation_rdc_output.csv", rdcData, delimiter=",", fmt="%s")
    np.savetxt("simulation_foodbank_output.csv", foodbankData, delimiter=",", fmt="%s")


#Run the actual simulation:
run_simulation()

