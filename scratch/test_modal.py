import os
import pygame
import sys

# Set headless video driver
os.environ['SDL_VIDEODRIVER'] = 'dummy'
os.environ['SDL_AUDIODRIVER'] = 'dummy'

# Add directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)) + "/..")

pygame.init()
pygame.display.set_mode((1450, 950))

# Mock mouse position
click_pos = (960, 680)
pygame.mouse.get_pos = lambda: click_pos

from main import ErdosInvasionApp

def test_modal_click():
    print("Initializing App...")
    app = ErdosInvasionApp()
    
    # 1. Open the modal
    app.show_mode_info = True
    app.help_page_index = 0
    
    print("Updating hover states...")
    app._handle_events()
    
    # Verify hover state
    if not app.btn_modal_next.hovered:
        print("FAIL: NEXT button was not hovered!")
        sys.exit(1)
        
    print("Simulating MOUSEBUTTONDOWN...")
    down_event = pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=click_pos, button=1)
    pygame.event.post(down_event)
    app._handle_events()
    
    print("Simulating MOUSEBUTTONUP...")
    up_event = pygame.event.Event(pygame.MOUSEBUTTONUP, pos=click_pos, button=1)
    pygame.event.post(up_event)
    app._handle_events()
    
    # Check if help page index changed
    print(f"Modal help page index: {app.help_page_index}")
    if app.help_page_index != 1:
        print("FAIL: Modal help page index did not change to 1!")
        sys.exit(1)
        
    print("SUCCESS: Modal NEXT button click works perfectly!")

if __name__ == "__main__":
    test_modal_click()
