# Assignment — Backend Django Engineer (Spotter)

Build an API that takes inputs of start and finish location both within the USA.

- Return a map of the route along with optimal location to fuel up along the route — optimal mostly means cost effective based on fuel prices.
- Assume the vehicle has a maximum range of 500 miles so multiple fuel ups might need to be displayed on the route.
- Also return the total money spent on fuel assuming the vehicle achieves 10 miles per gallon.
- Use the attached file for a list of fuel prices (`fuel-prices-for-be-assessment.csv`).
- Find a free API yourself for the map and routing.

## Requirements

- Build the app in latest stable Django.
- Send results within 3 days of receiving the exercise.
- The API should return results quickly, the quicker the better.
- The API shouldn't need to call the free map/routing API too much. One call to the map/route API is ideal, two or three is acceptable.
- Make a Loom (5 minutes max) using Postman or similar to demonstrate the API working, with a quick overview of the code.
- Share the GitHub code.

## Data facts (measured 2026-12-10)

- 8,151 rows; columns: `OPIS Truckstop ID, Truckstop Name, Address, City, State, Rack ID, Retail Price`
- 6,739 unique OPIS IDs (duplicates exist, e.g. `PILOT TRAVEL CENTER #1243` / `PILOT #1243`)
- No latitude/longitude columns; addresses are highway-exit style (`I-44, EXIT 283 & US-69`)
- Price range: $2.687 – $6.399
