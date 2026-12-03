import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NgbModal } from '@ng-bootstrap/ng-bootstrap';
import { ConfigService } from 'app/config/config.service';
import { VariantReportsService } from 'app/variant-reports/variant-reports.service';
import { Observable, of } from 'rxjs';
import { PedigreeComponent } from './pedigree.component';
import { Store, StoreModule } from '@ngrx/store';

class MockVariantReportsService {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  public getFamilies(datasetId: string, groupName: string, counterId: number): Observable<string[]> {
    return of(['family1', 'family2', 'family3']);
  }
}


describe('PedigreeComponent', () => {
  let component: PedigreeComponent;
  let fixture: ComponentFixture<PedigreeComponent>;
  let modalService: NgbModal;
  let store: Store;
  const mockVariantReportsService = new MockVariantReportsService();

  beforeEach(async() => {
    await TestBed.configureTestingModule({
      declarations: [PedigreeComponent],
      providers: [
        {provide: VariantReportsService, useValue: mockVariantReportsService},
        ConfigService,
      ],
      imports: [StoreModule.forRoot({})]
    }).compileComponents();

    modalService = TestBed.inject(NgbModal);
    fixture = TestBed.createComponent(PedigreeComponent);
    component = fixture.componentInstance;

    const selectedDatasetMock = 'testId';

    // eslint-disable-next-line @typescript-eslint/no-unsafe-assignment
    store = TestBed.inject(Store);
    jest.spyOn(store, 'select').mockReturnValue(of(selectedDatasetMock));

    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('should have working return guard in the loadFamilyListData() function', () => {
    const getFamiliesSpy = jest.spyOn(mockVariantReportsService, 'getFamilies');

    component.groupName = 'groupName';
    component.counterId = 2;
    component.familyIdsList = ['1', '2', '3'];
    component.loadFamilyListData();
    expect(getFamiliesSpy).not.toHaveBeenCalled();

    component.familyIdsList = undefined;
    component.loadFamilyListData();
    expect(getFamiliesSpy).toHaveBeenCalledWith('testId', 'groupName', 2);
  });

  it('should open modal', () => {
    jest.spyOn(modalService, 'open');
    jest.spyOn(component, 'loadFamilyListData');
    component.openModal();
    expect(modalService.open).toHaveBeenCalledTimes(1);
  });

  it('should write the query into the form and submit it', () => {
    const form = document.createElement('form');
    const queryData = document.createElement('input');
    queryData.name = 'queryData';
    form.appendChild(queryData);
    const submitSpy = jest.spyOn(form, 'submit').mockImplementation(() => undefined);
    component.groupName = 'groupName';
    component.counterId = 2;

    component.onSubmit({ target: form } as unknown as SubmitEvent);

    expect(JSON.parse(queryData.value)).toStrictEqual({
      study_id: 'testId', group_name: 'groupName', counter_id: 2
    });
    expect(submitSpy).toHaveBeenCalledTimes(1);
  });
});
