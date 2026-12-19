import {Baby, Bitcoin, CarFront, Clapperboard, CloudRain, Coffee, DollarSign, Fuel, Gem, Goal, House, Plane, Smile, Sun, Trophy, TrendingDown, type LucideIcon} from "lucide-react";

export type Topic = "money" | "weather" | "sport" | "life" | "travel";

export type Claim = {id: string; text: string; topic: Topic; icon: LucideIcon};

/** Claims people say at dinner. Each one is asked through the normal live flow; nothing is pre-answered. */
export const CLAIMS: Claim[] = [
  {id: "mondays", text: "Mondays are the worst day to buy stocks.", topic: "money", icon: TrendingDown},
  {id: "weekend-rain", text: "It always rains more at the weekend.", topic: "weather", icon: CloudRain},
  {id: "home-advantage", text: "Home advantage in football is fading.", topic: "sport", icon: Goal},
  {id: "rocket-feather", text: "Petrol prices shoot up like a rocket and fall like a feather.", topic: "money", icon: Fuel},
  {id: "gold-crash", text: "Gold holds its value when stocks crash.", topic: "money", icon: Gem},
  {id: "bitcoin-inflation", text: "Bitcoin protects you from inflation.", topic: "money", icon: Bitcoin},
  {id: "rich-happy", text: "Richer countries are happier.", topic: "life", icon: Smile},
  {id: "rent-wages", text: "Rent is rising faster than wages.", topic: "money", icon: House},
  {id: "movies-longer", text: "Popular movies are getting longer.", topic: "life", icon: Clapperboard},
  {id: "hotter-summers", text: "Summers are hotter than when we were kids.", topic: "weather", icon: Sun},
  {id: "fewer-babies", text: "Everyone is having fewer babies.", topic: "life", icon: Baby},
  {id: "nba-threes", text: "NBA teams shoot twice as many threes as ten years ago.", topic: "sport", icon: Trophy},
  {id: "ev-takeover", text: "Electric cars are taking over.", topic: "travel", icon: CarFront},
  {id: "air-travel", text: "Air travel never recovered from COVID.", topic: "travel", icon: Plane},
  {id: "coffee-price", text: "Your coffee costs twice what it did five years ago.", topic: "money", icon: Coffee},
  {id: "dollar-2026", text: "The dollar has been the best-performing currency in 2026.", topic: "money", icon: DollarSign},
];

export const TOPIC_LABEL: Record<Topic, string> = {
  money: "Money", weather: "Weather", sport: "Sport", life: "Life", travel: "Getting around",
};
